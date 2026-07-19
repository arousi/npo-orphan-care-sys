# -*- coding: utf-8 -*-
"""
build_app() — regenerate main.ods into a self-contained LibreOffice "sheet app".

Runs as a UNO client against a LibreOffice listening on port 2002
(soffice --calc --accept="socket,host=localhost,port=2002;urp;").
Invoke with LibreOffice's bundled Python:

    "C:\\Program Files\\LibreOffice\\program\\python.exe" tools/build_input_forms.py

Idempotent. It (re)builds, from exports/forms_spec.json:
  * three input sheets (domain split via SHEET_ASSIGN), each form = optional id row
    (for edit/delete) + fields + Save/Delete buttons, mapping to its canonical table;
  * a hidden `_form_meta` [form_key, field, table, in_sheet, ftype, in_row, in_col,
    fk_target, required] that drives the engine;
  * `view_dashboards` — facts computed by the macro RefreshView() and written as
    plain values (layout/rows live in VIEW_ROWS + hidden `_view_meta`), plus a
    monthly in/out trend table and 4 embedded charts fed by those value cells;
  * an embedded Basic library `KahataynForms.Engine` (SubmitForm/DeleteRecord/RefreshView/
    ResolveFK/WriteTyped/Open_Event + Save_<key>/Del_<key> wrappers);
  * button wiring + the document `OnLoad` event -> RefreshView.

NOTE ON PIPELINE ORDER: tools/build_canonical_ods.py rewrites main.ods via pandas and
DROPS all of the above (macros, buttons, charts, formatting, _form_meta/_view_meta). Run
build_canonical_ods.py FIRST (schema reset), then this. Never the reverse.
"""
import os
import sys
import json
import uno
from com.sun.star.awt import Size as UnoSize
from com.sun.star.awt import Point as UnoPoint
from com.sun.star.awt import Rectangle as UnoRectangle
from com.sun.star.beans import PropertyValue
from com.sun.star.lang import Locale

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "..", "exports", "forms_spec.json")
sys.path.insert(0, HERE)
from canonical_schema import FOREIGN_KEYS  # noqa: E402  (single FK source of truth)

# ---- form -> input sheet (workflow split; edit here to move a form) ----
# UX rule: a person and every role they can take (orphan / guardian / donor /
# volunteer) live on ONE sheet; the family workflow (family + assessment) has
# its own sheet; money moves together; attachments/contact details together.
DEFAULT_SHEET = "input_dashboards"
SHEET_ASSIGN = {
    "person": "input_dashboards", "orphan": "input_dashboards",
    "donor": "input_dashboards", "volunteer": "input_dashboards",
    "family": "input_Family-الأسرة", "representative": "input_Family-الأسرة",
    "assessment": "input_Family-الأسرة",
    "donation": "input_Donor-التبرع", "sponsorship": "input_Donor-التبرع",
    "disbursement": "input_Donor-التبرع",
    "contact": "input_Utility-المرفقات", "bank_account": "input_Utility-المرفقات",
    "document": "input_Utility-المرفقات",
}

# fields the engine computes — never rendered as inputs, never saved from a form
COMPUTED_FIELDS = {("assessment", "is_accepted")}

# ---- Arabic names for DB sheet tabs (+ a couple of app sheets) ----
SHEET_AR = {
    "cities": "المدن", "schools": "المدارس", "banks": "المصارف",
    "bank_branches": "فروع المصارف", "deposit_types": "أنواع الإيداع",
    "document_types": "أنواع المستندات", "sponsorship_types": "أنواع الكفالة",
    "eligibility_criteria": "معايير الاستحقاق",
    "persons": "الأشخاص", "contacts": "جهات الاتصال",
    "bank_accounts": "الحسابات المصرفية", "families": "الأسر",
    "representatives": "الممثلون", "family_members": "أفراد الأسرة",
    "orphans": "الأيتام", "donors": "المتبرعون", "volunteers": "المتطوعون",
    "volunteer_activities": "أنشطة المتطوعين", "employees": "الموظفون",
    "system_users": "مستخدمو النظام", "sponsorships": "الكفالات",
    "donations": "التبرعات", "disbursements": "المصروفات",
    "assessments": "التقييمات", "documents": "المستندات", "audit_log": "سجل التدقيق",
    "view_dashboards": "لوحة المؤشرات", "search": "بحث شامل",
    "followup": "متابعة التنبيهات",
}

# ---- Arabic labels for DB columns (matched by English name / token) ----
COL_AR = {
    "id": "المعرف", "name": "الاسم", "location": "الموقع", "city_id": "المدينة",
    "bank_id": "المصرف", "bank_branch_id": "الفرع", "is_recurring": "متكرر",
    "max_children": "أقصى عدد أطفال", "max_net_income": "أقصى صافي دخل",
    "min_amount": "أدنى مبلغ", "max_amount": "أقصى مبلغ",
    "first_name": "الاسم الأول", "middle_name": "الاسم الأوسط", "last_name": "اللقب",
    "gender": "الجنس", "birth_date": "تاريخ الميلاد", "national_id": "الرقم الوطني",
    "created_at": "تاريخ الإنشاء", "updated_at": "تاريخ التحديث", "person_id": "الشخص",
    "primary_phone": "الهاتف الأساسي", "phone2": "هاتف آخر", "whatsapp": "واتساب",
    "email": "البريد الإلكتروني", "address": "العنوان", "number": "رقم الحساب",
    "iban": "الآيبان", "family_code": "رمز الأسرة", "status": "الحالة", "notes": "ملاحظات",
    "family_id": "الأسرة", "role": "الصفة", "school_id": "المدرسة",
    "health_status": "الحالة الصحية", "is_adult": "بالغ", "is_active": "نشِط",
    "assigned_volunteer_id": "المتطوع المسؤول", "donor_code": "رمز المتبرع",
    "donor_type": "نوع المتبرع", "join_date": "تاريخ الانضمام",
    "volunteer_code": "رمز المتطوع", "specialization": "التخصص",
    "activity_type": "نوع النشاط", "description": "الوصف", "activity_date": "تاريخ النشاط",
    "hours_spent": "عدد الساعات", "username": "اسم المستخدم", "password_hash": "كلمة المرور",
    "last_login": "آخر دخول", "orphan_id": "اليتيم", "donor_id": "المتبرع",
    "volunteer_id": "المتطوع", "sponsorship_type_id": "نوع الكفالة",
    "start_date": "تاريخ البداية", "end_date": "تاريخ النهاية", "amount": "المبلغ",
    "currency": "العملة", "deposit_type_id": "نوع الإيداع", "reference": "الرقم المرجعي",
    "date": "التاريخ", "sponsorship_id": "الكفالة", "donation_id": "التبرع",
    "payment_date": "تاريخ الدفع", "method": "طريقة الدفع", "reference_number": "الرقم المرجعي",
    "rep_id": "الممثل", "salary": "المرتب", "side_income": "دخل جانبي",
    "gov_support_daman": "دعم الضمان", "gov_support_tadamun": "دعم التضامن",
    "gov_support_child": "دعم الطفل", "rent": "الإيجار", "utilities": "المرافق",
    "food": "الغذاء", "education": "التعليم", "health": "الصحة",
    "other_expenses": "مصاريف أخرى", "is_accepted": "مقبولة", "document_type_id": "نوع المستند",
    "owner_type": "نوع المالك", "owner_id": "معرف المالك", "path": "المسار",
    "issue_date": "تاريخ الإصدار", "expiry_date": "تاريخ الانتهاء", "table_name": "الجدول",
    "record_id": "معرف السجل", "action": "الإجراء", "reason": "السبب",
    "by_user": "المستخدم", "at": "الوقت",
}

# ---- view_dashboards layout (single source; _view_meta records the rows) ----
VIEW_ROWS = [
    ("title", "Kahatayn  -  Orphan Care Dashboard   |   كهاتين - لوحة رعاية الأيتام"),
    ("refresh",),                      # macro writes the 'Refreshed:' line here
    ("blank",),
    ("section", "KEY FIGURES   |   مؤشرات رئيسية"),
    ("metric", "families", "Families   |   الأسر"),
    ("metric", "orphans", "Orphans (total)   |   الأيتام (الإجمالي)"),
    ("metric", "orphans_active", "   active   |   النشطون"),
    ("metric", "orphans_adults", "   adults   |   البالغون"),
    ("metric", "orphans_minors", "   minors   |   القُصّر"),
    ("metric", "volunteers", "Volunteers   |   المتطوعون"),
    ("metric", "donors", "Donors   |   المتبرعون"),
    ("metric", "active_sponsorships", "Active sponsorships   |   الكفالات النشطة"),
    ("blank",),
    ("section", "ALERTS   |   تنبيهات"),
    ("metric", "turning_18", "Orphans turning 18 (within 6 months)   |   أيتام سيبلغون 18 (خلال 6 أشهر)"),
    ("metric", "orphans_unsponsored", "Orphans without a kafeel   |   أيتام بلا كفيل"),
    ("metric", "expiring_kafala", "Kafalas expiring (within 60 days)   |   كفالات تنتهي (خلال 60 يوماً)"),
    ("metric", "docs_expiring", "Documents expiring (within 60 days)   |   مستندات تنتهي (خلال 60 يوماً)"),
    ("metric", "fam_never_assessed", "Families never assessed   |   أسر لم تُقيَّم"),
    ("metric", "fam_stale_assess", "Assessments outdated (>1 year)   |   تقييمات قديمة (أكثر من سنة)"),
    ("metric", "donors_lapsed", "Donors inactive (6 months)   |   متبرعون غير نشطين (6 أشهر)"),
    ("metric", "families_eligible", "Families eligible (latest assessment)   |   الأسر المستحقة (آخر تقييم)"),
    ("metric", "elig_threshold", "Eligibility threshold: net income ≤   |   حد الاستحقاق: صافي الدخل ≤"),
    ("blank",),
    ("section", "FINANCIAL  (LYD)   |   المالية (د.ل)"),
    ("metric", "donations_total", "Total donations (in)   |   إجمالي التبرعات"),
    ("metric", "disbursed_total", "Disbursed (completed only)   |   المصروفات (المنفذة فقط)"),
    ("metric", "balance", "Balance (in - out)   |   الرصيد"),
    ("metric", "committed_kafala", "Committed kafala (active)   |   التزامات الكفالات النشطة"),
    ("metric", "disb_pending", "Pending disbursements   |   مصروفات قيد التنفيذ"),
    ("metric", "fx_excluded", "Non-LYD rows excluded from totals   |   سجلات بعملات أخرى (مستبعدة)"),
    ("metric", "hh_income", "Household income (assessed)   |   دخل الأسر المقيَّمة"),
    ("metric", "hh_expenses", "Household expenses (assessed)   |   مصاريف الأسر المقيَّمة"),
    ("metric", "avg_net", "Avg net income / assessment   |   متوسط صافي الدخل"),
    ("blank",),
    ("section", "SPONSORSHIPS BY TYPE   |   الكفالات حسب النوع"),
    ("metric", "spons_yearly", "Yearly   |   سنوية"),
    ("metric", "spons_monthly", "Monthly   |   شهرية"),
    ("metric", "spons_onetime", "One-time   |   مرة واحدة"),
    ("metric", "spons_other", "Other types   |   أنواع أخرى"),
    ("blank",),
    ("section", "FAMILIES BY STATUS   |   الأسر حسب الحالة"),
    ("metric", "fam_active", "Active   |   نشطة"),
    ("metric", "fam_inactive", "Inactive   |   غير نشطة"),
    ("metric", "fam_completed", "Completed   |   مكتملة"),
    ("blank",),
    ("section", "DONATIONS BY METHOD (LYD)   |   التبرعات حسب الطريقة"),
    ("metric", "cash", "Cash   |   نقداً"),
    ("metric", "bank_transfer", "Bank transfer   |   تحويل مصرفي"),
    ("metric", "method_other", "Other methods   |   طرق أخرى"),
]
MONEY_METRICS = {"donations_total", "disbursed_total", "balance", "hh_income",
                 "hh_expenses", "avg_net", "cash", "bank_transfer", "method_other",
                 "elig_threshold", "committed_kafala", "disb_pending"}

# alert metric values get an amber background so they stand out
ALERT_METRICS = {"turning_18", "orphans_unsponsored", "expiring_kafala",
                 "docs_expiring", "fam_never_assessed", "fam_stale_assess",
                 "donors_lapsed", "fx_excluded"}

FORMS_PER_BAND = 4
SLOT_COLS = 3
INPUT_BG = 0xFFFDE7
HEADER_BG = 0x2980B9
TITLE_BG = 0x2C3E50
CLEAR_BG = 0x7F8C8D
BTN_W, BTN_H = 3600, 700

# Arabic half of each input sheet's title (tab names stay as-is)
INPUT_TITLE_AR = {
    "input_dashboards": "الأشخاص والأدوار",
    "input_Family-الأسرة": "الأسرة والتقييم",
    "input_Donor-التبرع": "الكفالات والتبرعات",
    "input_Utility-المرفقات": "المستندات والمرفقات",
}

TREND_MONTHS = 6

REFRESH_URI = ("vnd.sun.star.script:KahataynForms.Engine.RefreshView"
               "?language=Basic&location=document")


# ============================================================ UNO connection
def connect():
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext(
        "com.sun.star.bridge.UnoUrlResolver", local)
    ctx = resolver.resolve(
        "uno:socket,host=localhost,port=2002;urp;StarOffice.ComponentContext")
    desktop = ctx.ServiceManager.createInstanceWithContext(
        "com.sun.star.frame.Desktop", ctx)
    for comp in desktop.Components:
        try:
            if (comp.supportsService("com.sun.star.sheet.SpreadsheetDocument")
                    and comp.getURL().endswith("main.ods")):
                return comp
        except Exception:
            pass
    raise RuntimeError("main.ods is not open in LibreOffice on port 2002.")


# ============================================================ sheet helpers
def _canon(name):
    """English token of a bilingual 'english | عربي' sheet/column name."""
    return name.split("|")[0].strip()


def aronly(label):
    """Arabic half of an 'EN | AR' UI label — dashboards are Arabic-only.
    UI labels ONLY — canonical DB sheet headers and tab names must STAY
    'english | عربي' because Canon()/convert.py key on the English token."""
    parts = [p.strip() for p in str(label).split("|")]
    if len(parts) == 2:
        return parts[1]
    return label


def get_or_add_sheet(doc, name, pos=None):
    sheets = doc.getSheets()
    sh = None
    if sheets.hasByName(name):
        sh = sheets.getByName(name)
    else:
        want = _canon(name)                   # find an already-bilingual tab by token
        for nm in sheets.ElementNames:
            if _canon(nm) == want:
                sh = sheets.getByName(nm)
                break
    if sh is None:
        sheets.insertNewByName(name, pos if pos is not None else sheets.getCount())
        sh = sheets.getByName(name)
    # EVERY sheet is RTL, and the flag must be set BEFORE any shape/chart is
    # placed — mixing LTR/RTL sheets flips the whole Calc UI per tab, and
    # flipping after placement mirrors shape coordinates out of view.
    if sh.TableLayout != 1:
        sh.TableLayout = 1                    # WritingMode2.RL_TB
    return sh


def bilingual_tab(doc, english, arabic):
    """Rename the sheet whose English token == english to 'english | arabic'."""
    sheets = doc.getSheets()
    for nm in list(sheets.ElementNames):
        if _canon(nm) == english:
            new = "%s | %s" % (english, arabic)
            if nm != new:
                sheets.getByName(nm).setName(new)
            return


def bilingualize_db_sheets(doc):
    """Rename entity/lookup sheet tabs + rewrite their headers bilingual. Skips
    the app sheets. Idempotent (works on already-bilingual names via the token)."""
    app = {"view_dashboards", "input_dashboards", "search", "guide", "followup",
           "_form_meta", "_view_meta", "_fk_meta", "_id_seq"}
    sheets = doc.getSheets()
    for nm in list(sheets.ElementNames):
        eng = _canon(nm)
        if eng in app or eng.startswith("input_"):
            continue
        sheet = sheets.getByName(nm)
        cur = sheet.createCursor()
        cur.gotoEndOfUsedArea(False)
        for c in range(cur.RangeAddress.EndColumn + 1):
            cell = sheet.getCellByPosition(c, 0)
            token = _canon(cell.getString())
            if token and token in COL_AR:
                cell.setString("%s | %s" % (token, COL_AR[token]))
                cell.CharWeight = 150
        if eng in SHEET_AR:
            bilingual_tab(doc, eng, SHEET_AR[eng])


def clear_cells(sheet, rng="A1:BZ600"):
    from com.sun.star.sheet.CellFlags import (VALUE, DATETIME, STRING, ANNOTATION,
                                              FORMULA, HARDATTR, STYLES, OBJECTS, EDITATTR)
    flags = (VALUE | DATETIME | STRING | ANNOTATION | FORMULA |
             HARDATTR | STYLES | OBJECTS | EDITATTR)
    sheet.getCellRangeByName(rng).clearContents(flags)


def clear_controls(sheet):
    dp = sheet.DrawPage
    while dp.Count > 0:
        dp.remove(dp.getByIndex(0))
    forms = dp.Forms
    while forms.Count > 0:
        forms.removeByIndex(0)


def add_button(doc, sheet, name, label, anchor_cell, bg, macro):
    """Clickable 'button' = rounded RectangleShape with an OnClick script.
    NOT a form control: the ODS writer silently DROPS form-control shapes on
    RTL sheets (the button models survive but their draw:control elements
    don't), so real CommandButtons vanish on the next open. Draw shapes
    serialize fine, events included. Also: never set shape.Anchor to a cell —
    that corrupts ODS serialization and hangs doc.store()."""
    shp = doc.createInstance("com.sun.star.drawing.RectangleShape")
    shp.Name = name
    sheet.DrawPage.add(shp)
    shp.setSize(UnoSize(BTN_W, BTN_H))
    pos = anchor_cell.Position
    shp.setPosition(UnoPoint(pos.X, pos.Y))
    shp.FillColor = bg
    shp.LineColor = 0x1F2D3D
    shp.CornerRadius = 150
    shp.setString(label)
    shp.CharColor = 0xFFFFFF
    shp.CharWeight = 150
    shp.CharHeight = 10
    ev = (_pv("EventType", "Script"),
          _pv("Script", "vnd.sun.star.script:KahataynForms.Engine.%s"
                        "?language=Basic&location=document" % macro))
    uno.invoke(shp.Events, "replaceByName",
               ("OnClick", uno.Any("[]com.sun.star.beans.PropertyValue", ev)))
    return shp


def money_key(doc):
    nf = doc.getNumberFormats()
    loc = Locale()
    fmt = "#,##0.00"
    k = nf.queryKey(fmt, loc, False)
    if k == -1:
        k = nf.addNew(fmt, loc)
    return k


# ============================================================ embedded Basic
BASIC_ENGINE = r'''Option Explicit

' English token of a bilingual "english | عربي" name (else the trimmed name).
Function Canon(sName As String) As String
    Dim p As Integer
    p = InStr(sName, "|")
    If p > 0 Then Canon = Trim(Left(sName, p - 1)) Else Canon = Trim(sName)
End Function

Function SheetByName(sName As String) As Object
    Dim oS As Object, nm() As String, i As Integer, want As String
    oS = ThisComponent.getSheets()
    If oS.hasByName(sName) Then
        SheetByName = oS.getByName(sName) : Exit Function
    End If
    want = Canon(sName)
    nm = oS.getElementNames()
    For i = 0 To UBound(nm)
        If Canon(nm(i)) = want Then SheetByName = oS.getByName(nm(i)) : Exit Function
    Next i
    SheetByName = Nothing
End Function

Function LastRow(oSheet As Object) As Long
    Dim oCur As Object
    oCur = oSheet.createCursor() : oCur.gotoEndOfUsedArea(False)
    LastRow = oCur.RangeAddress.EndRow
End Function

Function LastCol(oSheet As Object) As Long
    Dim oCur As Object
    oCur = oSheet.createCursor() : oCur.gotoEndOfUsedArea(False)
    LastCol = oCur.RangeAddress.EndColumn
End Function

Function HeaderCol(oSheet As Object, sName As String) As Integer
    Dim i As Integer, n As Integer
    n = LastCol(oSheet)
    For i = 0 To n
        If Canon(oSheet.getCellByPosition(i, 0).getString()) = sName Then HeaderCol = i : Exit Function
    Next i
    HeaderCol = -1
End Function

' Monotonic per-table id from the hidden _id_seq sheet — NEVER derived from the
' live max, so a deleted top row can't cause id reuse (which would silently
' repoint old FKs at a new record). Falls back to max+1 only to seed the counter.
Function NextId(oSheet As Object) As Long
    Dim oSeq As Object, tbl As String, r As Long, n As Long, mx As Double, c As Object
    tbl = Canon(oSheet.Name)
    oSeq = SheetByName("_id_seq")
    If Not IsNull(oSeq) Then
        n = LastRow(oSeq)
        For r = 1 To n
            If Canon(oSeq.getCellByPosition(0, r).getString()) = tbl Then
                NextId = CLng(oSeq.getCellByPosition(1, r).getValue()) + 1
                oSeq.getCellByPosition(1, r).setValue(NextId)
                Exit Function
            End If
        Next r
    End If
    mx = 0
    n = LastRow(oSheet)
    For r = 1 To n
        c = oSheet.getCellByPosition(0, r)
        If c.getType() = com.sun.star.table.CellContentType.VALUE Then
            If c.getValue() > mx Then mx = c.getValue()
        End If
    Next r
    NextId = CLng(mx) + 1
    If Not IsNull(oSeq) Then
        oSeq.getCellByPosition(0, LastRow(oSeq) + 1).setString(tbl)
        oSeq.getCellByPosition(1, LastRow(oSeq)).setValue(NextId)
    End If
End Function

Function FindRowById(oSheet As Object, sId As String) As Long
    Dim n As Long, r As Long, c As Object
    n = LastRow(oSheet)
    For r = 1 To n
        c = oSheet.getCellByPosition(0, r)
        If c.getType() = com.sun.star.table.CellContentType.VALUE Then
            If CStr(CLng(c.getValue())) = Trim(sId) Then FindRowById = r : Exit Function
        Else
            If Trim(c.getString()) = Trim(sId) Then FindRowById = r : Exit Function
        End If
    Next r
    FindRowById = -1
End Function

Function IsTrue(v) As Boolean
    Dim s As String
    If IsNumeric(v) Then IsTrue = (CDbl(v) <> 0) : Exit Function
    s = LCase(Trim(CStr(v)))
    IsTrue = (s = "true" Or s = "yes" Or s = "y" Or s = "1" Or s = "x")
End Function

Function NowStr() As String
    NowStr = Format(Now(), "YYYY-MM-DD") & " " & Right("0" & Hour(Now()), 2) & ":" & Right("0" & Minute(Now()), 2)
End Function

' ---- FK resolution: numeric id | persons full-name | code/name column ----
Function ResolveFK(sTarget As String, sVal As String) As String
    Dim oT As Object, r As Long, n As Long
    If sVal = "" Or IsNumeric(sVal) Then ResolveFK = sVal : Exit Function
    oT = SheetByName(sTarget)
    If IsNull(oT) Then ResolveFK = sVal : Exit Function
    n = LastRow(oT)
    If sTarget = "persons" Then
        Dim iFirst As Integer, iMid As Integer, iLast As Integer, f1 As String, f2 As String
        iFirst = HeaderCol(oT, "first_name") : iMid = HeaderCol(oT, "middle_name") : iLast = HeaderCol(oT, "last_name")
        For r = 1 To n
            f1 = LCase(Trim(oT.getCellByPosition(iFirst, r).getString() & " " & oT.getCellByPosition(iLast, r).getString()))
            f2 = LCase(Trim(oT.getCellByPosition(iFirst, r).getString() & " " & oT.getCellByPosition(iMid, r).getString() & " " & oT.getCellByPosition(iLast, r).getString()))
            If LCase(Trim(sVal)) = f1 Or LCase(Trim(sVal)) = f2 Then ResolveFK = oT.getCellByPosition(0, r).getString() : Exit Function
        Next r
        ResolveFK = sVal : Exit Function
    End If
    Dim keys(4) As String, k As Integer, nc As Integer
    keys(0) = "donor_code" : keys(1) = "family_code" : keys(2) = "volunteer_code" : keys(3) = "code" : keys(4) = "name"
    nc = -1
    For k = 0 To 4
        nc = HeaderCol(oT, keys(k))
        If nc >= 0 Then Exit For
    Next k
    If nc < 0 Then ResolveFK = sVal : Exit Function
    For r = 1 To n
        If LCase(Trim(oT.getCellByPosition(nc, r).getString())) = LCase(Trim(sVal)) Then ResolveFK = oT.getCellByPosition(0, r).getString() : Exit Function
    Next r
    ResolveFK = sVal
End Function

Sub WriteTyped(oSheet As Object, sField As String, nRow As Long, sVal As String, sType As String)
    If sVal = "" Then Exit Sub
    Dim c As Integer
    c = HeaderCol(oSheet, sField)
    If c < 0 Then Exit Sub
    Select Case sType
        Case "number", "currency"
            If IsNumeric(sVal) Then oSheet.getCellByPosition(c, nRow).setValue(CDbl(sVal)) Else oSheet.getCellByPosition(c, nRow).setString(sVal)
        Case "bool"
            If IsTrue(sVal) Then oSheet.getCellByPosition(c, nRow).setValue(1) Else oSheet.getCellByPosition(c, nRow).setValue(0)
        Case "link"
            If IsNumeric(sVal) Then oSheet.getCellByPosition(c, nRow).setValue(CDbl(sVal)) Else oSheet.getCellByPosition(c, nRow).setString(sVal)
        Case Else
            oSheet.getCellByPosition(c, nRow).setString(sVal)
    End Select
End Sub

Sub SetStatus(sSheet As String, sMsg As String)
    Dim o As Object, st As Object
    o = SheetByName(sSheet)
    If IsNull(o) Then Exit Sub
    st = o.getCellByPosition(0, 1)
    st.setString("آخر عملية: " & sMsg & "    " & NowStr())
    st.CharColor = RGB(39, 174, 96)
    st.CharWeight = com.sun.star.awt.FontWeight.BOLD
End Sub

Sub SubmitForm(sKey As String)
    On Error GoTo FailSave
    Dim oMeta As Object, oIn As Object, oT As Object
    Dim n As Long, r As Long, sTable As String, sInSheet As String
    Dim sField As String, sType As String, nR As Long, nC As Long, sFK As String, sReq As String, sVal As String, sRaw As String
    Dim fld(300) As String, ftp(300) As String, vals(300) As String, cnt As Integer
    Dim clrR(300) As Long, clrC(300) As Long, clrN As Integer
    Dim sId As String, missing As String, i As Integer

    oMeta = SheetByName("_form_meta")
    If IsNull(oMeta) Then MsgBox "ورقة _form_meta مفقودة — أعد بناء الملف  |  Missing _form_meta sheet — rebuild the app.", 16, "Kahatayn" : Exit Sub
    n = LastRow(oMeta)
    sTable = "" : sInSheet = "" : cnt = 0 : clrN = 0 : missing = "" : sId = ""

    For r = 1 To n
        If oMeta.getCellByPosition(0, r).getString() = sKey Then
            sTable = oMeta.getCellByPosition(2, r).getString()
            sInSheet = oMeta.getCellByPosition(3, r).getString()
            sField = oMeta.getCellByPosition(1, r).getString()
            sType = oMeta.getCellByPosition(4, r).getString()
            nR = CLng(oMeta.getCellByPosition(5, r).getValue())
            nC = CLng(oMeta.getCellByPosition(6, r).getValue())
            sFK = oMeta.getCellByPosition(7, r).getString()
            sReq = oMeta.getCellByPosition(8, r).getString()
            oIn = SheetByName(sInSheet)
            If IsNull(oIn) Then MsgBox "ورقة الإدخال مفقودة  |  Missing input sheet: " & sInSheet, 16, "Kahatayn" : Exit Sub
            sRaw = Trim(oIn.getCellByPosition(nC, nR).getString())
            clrR(clrN) = nR : clrC(clrN) = nC : clrN = clrN + 1
            If sField = "id" Then
                sId = sRaw
            Else
                sVal = sRaw
                If sFK <> "" And sVal <> "" Then
                    sVal = ResolveFK(sFK, sVal)
                    If Not IsNumeric(sVal) Then
                        MsgBox "تعذر العثور على '" & sRaw & "' في جدول " & sFK & " — أدخل معرفاً أو رمزاً أو اسماً صحيحاً" & Chr(10) & "Could not resolve " & sField & " = '" & sRaw & "' in " & sFK & ". Enter a valid id, code, or name.", 48, "Kahatayn"
                        Exit Sub
                    End If
                End If
                fld(cnt) = sField : ftp(cnt) = sType : vals(cnt) = sVal : cnt = cnt + 1
                If sReq = "1" And sRaw = "" Then missing = missing & Chr(10) & "  - " & sField
            End If
        End If
    Next r

    If sTable = "" Then MsgBox "نموذج غير معروف  |  Unknown form: " & sKey, 16, "Kahatayn" : Exit Sub
    If sId = "" And missing <> "" Then MsgBox "يرجى تعبئة الحقول المطلوبة  |  Please fill required field(s):" & missing, 48, "Kahatayn" : Exit Sub

    oT = SheetByName(sTable)
    If IsNull(oT) Then MsgBox "ورقة الجدول مفقودة  |  Missing table sheet: " & sTable, 16, "Kahatayn" : Exit Sub

    Dim nRow As Long, newId As Long, act As String
    If sId <> "" Then
        nRow = FindRowById(oT, sId)
        If nRow < 0 Then MsgBox "المعرف " & sId & " غير موجود في " & sTable & "  |  id " & sId & " not found in " & sTable & ".", 48, "Kahatayn" : Exit Sub
        act = "updated"
    Else
        ' guard the costliest mistake: forgetting Load and silently duplicating
        If MsgBox("Create a NEW " & sTable & " record?  |  إنشاء سجل جديد في " & sTable & "؟", 4 + 32, "Kahatayn") <> 6 Then Exit Sub
        newId = NextId(oT)
        nRow = LastRow(oT) + 1
        oT.getCellByPosition(0, nRow).setValue(newId)
        sId = CStr(newId) : act = "added"
    End If

    For i = 0 To cnt - 1
        WriteTyped oT, fld(i), nRow, vals(i), ftp(i)
    Next i

    oIn = SheetByName(sInSheet)
    For i = 0 To clrN - 1
        oIn.getCellByPosition(clrC(i), clrR(i)).setString("")
    Next i

    AppendAudit sTable, sId, act
    Dim actAr As String
    If act = "added" Then actAr = "تمت الإضافة إلى" Else actAr = "تم التحديث في"
    SetStatus sInSheet, actAr & " " & sTable & " (المعرف " & sId & ")"
    RefreshView()
    Exit Sub
FailSave:
    MsgBox "لم يتم الحفظ — خطأ غير متوقع في نموذج (" & sKey & "):" & Chr(10) & Error$ & "  [سطر " & Erl & "]" & Chr(10) & Chr(10) & "Save failed (" & sKey & "): " & Error$ & "  [line " & Erl & "]", 16, "Kahatayn"
End Sub

Sub DeleteRecord(sKey As String)
    On Error GoTo FailDel
    Dim oMeta As Object, oIn As Object, oT As Object
    Dim n As Long, r As Long, sTable As String, sInSheet As String, idR As Long, idC As Long, sId As String, ok As Boolean
    oMeta = SheetByName("_form_meta")
    If IsNull(oMeta) Then Exit Sub
    n = LastRow(oMeta) : ok = False
    For r = 1 To n
        If oMeta.getCellByPosition(0, r).getString() = sKey And oMeta.getCellByPosition(1, r).getString() = "id" Then
            sTable = oMeta.getCellByPosition(2, r).getString()
            sInSheet = oMeta.getCellByPosition(3, r).getString()
            idR = CLng(oMeta.getCellByPosition(5, r).getValue())
            idC = CLng(oMeta.getCellByPosition(6, r).getValue())
            ok = True : Exit For
        End If
    Next r
    If Not ok Then MsgBox "لا يوجد حقل معرف للنموذج  |  No id field for form " & sKey, 16, "Kahatayn" : Exit Sub
    oIn = SheetByName(sInSheet)
    sId = Trim(oIn.getCellByPosition(idC, idR).getString())
    If sId = "" Then MsgBox "أدخل المعرف في النموذج أولاً ثم اضغط حذف  |  Enter an id in the form to delete.", 48, "Kahatayn" : Exit Sub
    oT = SheetByName(sTable)
    Dim nRow As Long
    nRow = FindRowById(oT, sId)
    If nRow < 0 Then MsgBox "المعرف " & sId & " غير موجود في " & sTable & "  |  id " & sId & " not found in " & sTable & ".", 48, "Kahatayn" : Exit Sub

    ' referential guard: refuse to delete while other tables still point here
    Dim oFK As Object, fr As Long, fn As Long, refMsg As String, oC As Object, cc As Integer, rr As Long, hits As Long
    oFK = SheetByName("_fk_meta")
    refMsg = ""
    If Not IsNull(oFK) Then
        fn = LastRow(oFK)
        For fr = 1 To fn
            If oFK.getCellByPosition(2, fr).getString() = sTable Then
                oC = SheetByName(oFK.getCellByPosition(0, fr).getString())
                If Not IsNull(oC) Then
                    cc = HeaderCol(oC, oFK.getCellByPosition(1, fr).getString())
                    If cc >= 0 Then
                        hits = 0
                        For rr = 1 To LastRow(oC)
                            If Trim(oC.getCellByPosition(cc, rr).getString()) = Trim(sId) Then hits = hits + 1
                        Next rr
                        If hits > 0 Then refMsg = refMsg & Chr(10) & "  - " & oFK.getCellByPosition(0, fr).getString() & "." & oFK.getCellByPosition(1, fr).getString() & "  (" & hits & ")"
                    End If
                End If
            End If
        Next fr
    End If
    If refMsg <> "" Then
        MsgBox "Cannot delete " & sTable & " id " & sId & " — still referenced by:" & refMsg & Chr(10) & Chr(10) & "لا يمكن الحذف — السجل مُستخدم في جداول أخرى", 16, "Kahatayn"
        Exit Sub
    End If

    If MsgBox("Delete " & sTable & " id " & sId & " ?  This cannot be undone.  |  حذف نهائي؟", 4 + 48, "Kahatayn") <> 6 Then Exit Sub
    AppendAudit sTable, sId, "delete"
    oT.getRows().removeByIndex(nRow, 1)
    oIn.getCellByPosition(idC, idR).setString("")
    SetStatus sInSheet, "تم الحذف من " & sTable & " (المعرف " & sId & ")"
    RefreshView()
    Exit Sub
FailDel:
    MsgBox "لم يتم الحذف — خطأ غير متوقع (" & sKey & "):" & Chr(10) & Error$ & "  [سطر " & Erl & "]" & Chr(10) & Chr(10) & "Delete failed (" & sKey & "): " & Error$ & "  [line " & Erl & "]", 16, "Kahatayn"
End Sub

' Load an existing record into its form: type an id, a code, or a name into the
' id cell, click Load, edit what you need, then Save (Save updates by id).
Sub LoadForm(sKey As String)
    On Error GoTo FailLoad
    Dim oMeta As Object, oIn As Object, oT As Object
    Dim n As Long, r As Long, sTable As String, sInSheet As String, sId As String
    Dim nR As Long, nC As Long, sField As String, tCol As Integer, tRow As Long
    oMeta = SheetByName("_form_meta")
    If IsNull(oMeta) Then Exit Sub
    n = LastRow(oMeta)

    ' pass 1: find the form's table + id cell, resolve what the user typed
    For r = 1 To n
        If oMeta.getCellByPosition(0, r).getString() = sKey And oMeta.getCellByPosition(1, r).getString() = "id" Then
            sTable = oMeta.getCellByPosition(2, r).getString()
            sInSheet = oMeta.getCellByPosition(3, r).getString()
            nR = CLng(oMeta.getCellByPosition(5, r).getValue())
            nC = CLng(oMeta.getCellByPosition(6, r).getValue())
            Exit For
        End If
    Next r
    If sTable = "" Then Exit Sub
    oIn = SheetByName(sInSheet)
    sId = Trim(oIn.getCellByPosition(nC, nR).getString())
    If sId = "" Then
        MsgBox "Type an id, a code, or a name into the id cell, then click Load." & Chr(10) & "اكتب المعرف أو الرمز أو الاسم في خانة المعرف ثم اضغط تحميل", 48, "Kahatayn"
        Exit Sub
    End If
    If Not IsNumeric(sId) Then sId = ResolveFK(sTable, sId)
    oT = SheetByName(sTable)
    tRow = FindRowById(oT, sId)
    If tRow < 0 Then
        MsgBox "'" & sId & "' غير موجود في " & sTable & "  |  not found in " & sTable & ".", 48, "Kahatayn"
        Exit Sub
    End If
    oIn.getCellByPosition(nC, nR).setString(CStr(sId))

    ' pass 2: copy every field of that row into the form
    For r = 1 To n
        If oMeta.getCellByPosition(0, r).getString() = sKey And oMeta.getCellByPosition(1, r).getString() <> "id" Then
            sField = oMeta.getCellByPosition(1, r).getString()
            tCol = HeaderCol(oT, sField)
            If tCol >= 0 Then
                oIn.getCellByPosition(CLng(oMeta.getCellByPosition(6, r).getValue()), CLng(oMeta.getCellByPosition(5, r).getValue())).setString(oT.getCellByPosition(tCol, tRow).getString())
            End If
        End If
    Next r
    Exit Sub
FailLoad:
    MsgBox "لم يتم التحميل — خطأ غير متوقع (" & sKey & "):" & Chr(10) & Error$ & "  [سطر " & Erl & "]" & Chr(10) & Chr(10) & "Load failed (" & sKey & "): " & Error$ & "  [line " & Erl & "]", 16, "Kahatayn"
End Sub

Sub ClearForm(sKey As String)
    On Error GoTo FailClear
    Dim oMeta As Object, oIn As Object, n As Long, r As Long
    oMeta = SheetByName("_form_meta")
    If IsNull(oMeta) Then Exit Sub
    n = LastRow(oMeta)
    For r = 1 To n
        If oMeta.getCellByPosition(0, r).getString() = sKey Then
            oIn = SheetByName(oMeta.getCellByPosition(3, r).getString())
            If Not IsNull(oIn) Then
                oIn.getCellByPosition(CLng(oMeta.getCellByPosition(6, r).getValue()), CLng(oMeta.getCellByPosition(5, r).getValue())).setString("")
            End If
        End If
    Next r
    Exit Sub
FailClear:
    MsgBox "لم يتم المسح (" & sKey & "): " & Error$ & Chr(10) & "Clear failed (" & sKey & "): " & Error$, 16, "Kahatayn"
End Sub

' compile probe — the builder invokes this after injecting the module; if ANY
' syntax error exists the whole module fails to compile and the build aborts
Sub Ping
End Sub

' append a forensic row to audit_log (best-effort; single-user app, no login)
Sub AppendAudit(sTable As String, sId As String, sAction As String)
    On Error Resume Next
    Dim oL As Object, nRow As Long, c As Integer
    oL = SheetByName("audit_log")
    If IsNull(oL) Then Exit Sub
    nRow = LastRow(oL) + 1
    oL.getCellByPosition(0, nRow).setValue(NextId(oL))
    c = HeaderCol(oL, "table_name") : If c >= 0 Then oL.getCellByPosition(c, nRow).setString(sTable)
    c = HeaderCol(oL, "record_id") : If c >= 0 Then oL.getCellByPosition(c, nRow).setString(sId)
    c = HeaderCol(oL, "action") : If c >= 0 Then oL.getCellByPosition(c, nRow).setString(sAction)
    c = HeaderCol(oL, "by_user") : If c >= 0 Then oL.getCellByPosition(c, nRow).setString("local")
    c = HeaderCol(oL, "at") : If c >= 0 Then oL.getCellByPosition(c, nRow).setString(NowStr())
End Sub

Function RoundMoney(v As Double) As Double
    If v < 0 Then
        RoundMoney = -Int(-v * 100 + 0.5) / 100
    Else
        RoundMoney = Int(v * 100 + 0.5) / 100
    End If
End Function

' ---------- dashboard compute (read each sheet once via getDataArray) ----------
Function Grid(sName As String)
    Dim oS As Object, oCur As Object
    oS = SheetByName(sName)
    If IsNull(oS) Then Grid = Null : Exit Function
    oCur = oS.createCursor() : oCur.gotoEndOfUsedArea(False)
    Grid = oS.getCellRangeByPosition(0, 0, oCur.RangeAddress.EndColumn, oCur.RangeAddress.EndRow).getDataArray()
End Function

Function ColIx(grid, sName As String) As Integer
    Dim i As Integer
    ColIx = -1
    If IsNull(grid) Then Exit Function
    For i = 0 To UBound(grid(0))
        If Canon(CStr(grid(0)(i))) = sName Then ColIx = i : Exit Function
    Next i
End Function

Function CountRows(grid) As Long
    Dim r As Long, n As Long
    If IsNull(grid) Then Exit Function
    For r = 1 To UBound(grid)
        If IsNumeric(grid(r)(0)) Then If CDbl(grid(r)(0)) > 0 Then n = n + 1
    Next r
    CountRows = n
End Function

Function SumCol(grid, sCol As String) As Double
    Dim c As Integer, r As Long, s As Double
    If IsNull(grid) Then Exit Function
    c = ColIx(grid, sCol) : If c < 0 Then Exit Function
    For r = 1 To UBound(grid)
        If IsNumeric(grid(r)(c)) Then s = s + CDbl(grid(r)(c))
    Next r
    SumCol = s
End Function

Function SumWhereNum(grid, sSum As String, sFilt As String, num As Double) As Double
    Dim cs As Integer, cf As Integer, cCur As Integer, r As Long, s As Double
    If IsNull(grid) Then Exit Function
    cs = ColIx(grid, sSum) : cf = ColIx(grid, sFilt)
    If cs < 0 Or cf < 0 Then Exit Function
    cCur = ColIx(grid, "currency")
    For r = 1 To UBound(grid)
        If IsNumeric(grid(r)(cf)) And IsLYDRow(grid, r, cCur) Then
            If CDbl(grid(r)(cf)) = num And IsNumeric(grid(r)(cs)) Then s = s + CDbl(grid(r)(cs))
        End If
    Next r
    SumWhereNum = RoundMoney(s)
End Function

Function CountStr(grid, sCol As String, sVal As String) As Long
    Dim c As Integer, r As Long, n As Long
    If IsNull(grid) Then Exit Function
    c = ColIx(grid, sCol) : If c < 0 Then Exit Function
    For r = 1 To UBound(grid)
        If LCase(Trim(CStr(grid(r)(c)))) = LCase(sVal) Then n = n + 1
    Next r
    CountStr = n
End Function

Function CountNum(grid, sCol As String, num As Double) As Long
    Dim c As Integer, r As Long, n As Long
    If IsNull(grid) Then Exit Function
    c = ColIx(grid, sCol) : If c < 0 Then Exit Function
    For r = 1 To UBound(grid)
        If IsNumeric(grid(r)(c)) Then If CDbl(grid(r)(c)) = num Then n = n + 1
    Next r
    CountNum = n
End Function

Function CountTrue(grid, sCol As String) As Long
    Dim c As Integer, r As Long, n As Long
    If IsNull(grid) Then Exit Function
    c = ColIx(grid, sCol) : If c < 0 Then Exit Function
    For r = 1 To UBound(grid)
        If IsTrue(grid(r)(c)) Then n = n + 1
    Next r
    CountTrue = n
End Function

Function SumWhereStr(grid, sSum As String, sFilt As String, sVal As String) As Double
    Dim cs As Integer, cf As Integer, r As Long, s As Double
    If IsNull(grid) Then Exit Function
    cs = ColIx(grid, sSum) : cf = ColIx(grid, sFilt)
    If cs < 0 Or cf < 0 Then Exit Function
    For r = 1 To UBound(grid)
        If LCase(Trim(CStr(grid(r)(cf)))) = LCase(sVal) And IsNumeric(grid(r)(cs)) Then s = s + CDbl(grid(r)(cs))
    Next r
    SumWhereStr = RoundMoney(s)
End Function

' True for the rows every LYD money metric may include: currency blank or LYD
Function IsLYDRow(grid, r As Long, cCur As Integer) As Boolean
    Dim cur As String
    If cCur < 0 Then IsLYDRow = True : Exit Function
    cur = LCase(Trim(CStr(grid(r)(cCur))))
    IsLYDRow = (cur = "" Or cur = "lyd")
End Function

' LYD-only sum of a money column (blank currency counts as LYD)
Function SumMoneyLYD(grid, sCol As String) As Double
    Dim c As Integer, cCur As Integer, r As Long, s As Double
    If IsNull(grid) Then Exit Function
    c = ColIx(grid, sCol) : If c < 0 Then Exit Function
    cCur = ColIx(grid, "currency")
    For r = 1 To UBound(grid)
        If IsLYDRow(grid, r, cCur) And IsNumeric(grid(r)(c)) Then s = s + CDbl(grid(r)(c))
    Next r
    SumMoneyLYD = RoundMoney(s)
End Function

' rows in a foreign (non-LYD, non-blank) currency — excluded from all totals
Function NonLYD(grid) As Long
    Dim cCur As Integer, r As Long, n As Long
    If IsNull(grid) Then Exit Function
    cCur = ColIx(grid, "currency")
    If cCur < 0 Then Exit Function
    For r = 1 To UBound(grid)
        If Not IsLYDRow(grid, r, cCur) Then n = n + 1
    Next r
    NonLYD = n
End Function

' money OUT that actually left: LYD rows whose status is not pending/failed
' (blank status = legacy row, counted as completed)
Function DisbursedTotal(dsb) As Double
    Dim cA As Integer, cS As Integer, cCur As Integer, r As Long, s As Double, st As String
    If IsNull(dsb) Then Exit Function
    cA = ColIx(dsb, "amount") : cS = ColIx(dsb, "status") : cCur = ColIx(dsb, "currency")
    If cA < 0 Then Exit Function
    For r = 1 To UBound(dsb)
        st = ""
        If cS >= 0 Then st = LCase(Trim(CStr(dsb(r)(cS))))
        If st <> "pending" And st <> "failed" Then
            If IsLYDRow(dsb, r, cCur) And IsNumeric(dsb(r)(cA)) Then s = s + CDbl(dsb(r)(cA))
        End If
    Next r
    DisbursedTotal = RoundMoney(s)
End Function

' resolve a lookup row's id by its name column (never hardcode lookup ids)
Function LookupIdByName(sSheet As String, sWant As String) As Double
    Dim g, cN As Integer, cI As Integer, r As Long
    LookupIdByName = -1
    g = Grid(sSheet)
    If IsNull(g) Then Exit Function
    cN = ColIx(g, "name") : cI = ColIx(g, "id")
    If cN < 0 Or cI < 0 Then Exit Function
    For r = 1 To UBound(g)
        If LCase(Trim(CStr(g(r)(cN)))) = LCase(sWant) Then
            If IsNumeric(g(r)(cI)) Then LookupIdByName = CDbl(g(r)(cI))
            Exit Function
        End If
    Next r
End Function

' date value (Basic date serial as Double) of an ISO text date or a real date; 0 if unparseable
Function AsDateVal(v) As Double
    Dim s As String
    If IsNumeric(v) Then
        If CDbl(v) > 0 Then AsDateVal = CDbl(v)
        Exit Function
    End If
    s = Trim(CStr(v))
    If Len(s) >= 10 Then
        If IsNumeric(Left(s, 4)) And IsNumeric(Mid(s, 6, 2)) And IsNumeric(Mid(s, 9, 2)) Then
            AsDateVal = CDbl(DateSerial(CInt(Left(s, 4)), CInt(Mid(s, 6, 2)), CInt(Mid(s, 9, 2))))
        End If
    End If
End Function

' active, not-yet-adult orphans whose age is >= 17.5 years (needs persons.birth_date)
Function TurningEighteen(orph, per) As Long
    Dim cAct As Integer, cAd As Integer, cPid As Integer, cId As Integer, cBd As Integer
    Dim r As Long, r2 As Long, n As Long, bd As Double, agev As Double
    If IsNull(orph) Or IsNull(per) Then Exit Function
    cAct = ColIx(orph, "is_active") : cAd = ColIx(orph, "is_adult") : cPid = ColIx(orph, "person_id")
    cId = ColIx(per, "id") : cBd = ColIx(per, "birth_date")
    If cAct < 0 Or cAd < 0 Or cPid < 0 Or cId < 0 Or cBd < 0 Then Exit Function
    For r = 1 To UBound(orph)
        If IsTrue(orph(r)(cAct)) And Not IsTrue(orph(r)(cAd)) Then
            For r2 = 1 To UBound(per)
                If CStr(per(r2)(cId)) = CStr(orph(r)(cPid)) Then
                    bd = AsDateVal(per(r2)(cBd))
                    If bd > 0 Then
                        agev = (CDbl(Now()) - bd) / 365.25
                        If agev >= 17.5 Then n = n + 1
                    End If
                    Exit For
                End If
            Next r2
        End If
    Next r
    TurningEighteen = n
End Function

' active sponsorships whose end_date is within 60 days (or already past)
Function ExpiringKafala(spn) As Long
    Dim cSt As Integer, cEd As Integer, r As Long, n As Long, endv As Double
    If IsNull(spn) Then Exit Function
    cSt = ColIx(spn, "status") : cEd = ColIx(spn, "end_date")
    If cSt < 0 Or cEd < 0 Then Exit Function
    For r = 1 To UBound(spn)
        If LCase(Trim(CStr(spn(r)(cSt)))) = "active" Then
            endv = AsDateVal(spn(r)(cEd))
            If endv > 0 Then
                If endv - CDbl(Now()) <= 60 Then n = n + 1
            End If
        End If
    Next r
    ExpiringKafala = n
End Function

' eligibility threshold = max_net_income of the first eligibility_criteria row
Function EligThreshold() As Double
    Dim g, cT As Integer, r As Long
    g = Grid("eligibility_criteria")
    If IsNull(g) Then Exit Function
    cT = ColIx(g, "max_net_income")
    If cT < 0 Then Exit Function
    For r = 1 To UBound(g)
        If IsNumeric(g(r)(cT)) Then
            EligThreshold = CDbl(g(r)(cT))
            Exit Function
        End If
    Next r
End Function

' recompute is_accepted for EVERY assessment row: net income <= threshold.
' This is THE eligibility rule — is_accepted is never typed by hand, so any
' change to an assessment or to eligibility_criteria cascades on next refresh.
Sub RecalcEligibility()
    Dim oA As Object, r As Long, n As Long, thr As Double, net As Double
    Dim cSal As Integer, cSide As Integer, cDam As Integer, cTad As Integer, cChi As Integer
    Dim cRen As Integer, cUti As Integer, cFoo As Integer, cEdu As Integer, cHea As Integer, cOth As Integer, cAcc As Integer
    oA = SheetByName("assessments")
    If IsNull(oA) Then Exit Sub
    cSal = HeaderCol(oA, "salary") : cSide = HeaderCol(oA, "side_income")
    cDam = HeaderCol(oA, "gov_support_daman") : cTad = HeaderCol(oA, "gov_support_tadamun")
    cChi = HeaderCol(oA, "gov_support_child") : cRen = HeaderCol(oA, "rent")
    cUti = HeaderCol(oA, "utilities") : cFoo = HeaderCol(oA, "food")
    cEdu = HeaderCol(oA, "education") : cHea = HeaderCol(oA, "health")
    cOth = HeaderCol(oA, "other_expenses") : cAcc = HeaderCol(oA, "is_accepted")
    If cAcc < 0 Then Exit Sub
    thr = EligThreshold()
    n = LastRow(oA)
    For r = 1 To n
        If Trim(oA.getCellByPosition(0, r).getString()) <> "" Then
            net = oA.getCellByPosition(cSal, r).getValue() + oA.getCellByPosition(cSide, r).getValue() _
                + oA.getCellByPosition(cDam, r).getValue() + oA.getCellByPosition(cTad, r).getValue() _
                + oA.getCellByPosition(cChi, r).getValue() _
                - oA.getCellByPosition(cRen, r).getValue() - oA.getCellByPosition(cUti, r).getValue() _
                - oA.getCellByPosition(cFoo, r).getValue() - oA.getCellByPosition(cEdu, r).getValue() _
                - oA.getCellByPosition(cHea, r).getValue() - oA.getCellByPosition(cOth, r).getValue()
            If net <= thr Then
                oA.getCellByPosition(cAcc, r).setValue(1)
            Else
                oA.getCellByPosition(cAcc, r).setValue(0)
            End If
        End If
    Next r
End Sub

' latest-assessment score: date wins, id breaks ties (dated rows beat undated;
' backfilled older assessments can no longer masquerade as "latest")
Function AsrScore(asr, r As Long, cDt As Integer, cId As Integer) As Double
    Dim dv As Double, iv As Double
    dv = 0 : iv = 0
    If cDt >= 0 Then dv = AsDateVal(asr(r)(cDt))
    If cId >= 0 Then
        If IsNumeric(asr(r)(cId)) Then iv = CDbl(asr(r)(cId))
    End If
    AsrScore = dv * 1000000 + iv
End Function

' families whose LATEST assessment (by date, id tiebreak) is accepted
Function EligibleFamilies(asr) As Long
    Dim cFam As Integer, cId As Integer, cAcc As Integer, cDt As Integer
    Dim r As Long, r2 As Long, n As Long, best As Double, bestAcc As Boolean, seen As String, fid As String, sc As Double
    If IsNull(asr) Then Exit Function
    cFam = ColIx(asr, "family_id") : cId = ColIx(asr, "id") : cAcc = ColIx(asr, "is_accepted")
    cDt = ColIx(asr, "date")
    If cFam < 0 Or cId < 0 Or cAcc < 0 Then Exit Function
    seen = "|"
    For r = 1 To UBound(asr)
        fid = CStr(asr(r)(cFam))
        If fid <> "" And InStr(seen, "|" & fid & "|") = 0 Then
            seen = seen & fid & "|"
            best = -1 : bestAcc = False
            For r2 = 1 To UBound(asr)
                If CStr(asr(r2)(cFam)) = fid Then
                    sc = AsrScore(asr, r2, cDt, cId)
                    If sc > best Then
                        best = sc
                        bestAcc = IsTrue(asr(r2)(cAcc))
                    End If
                End If
            Next r2
            If bestAcc Then n = n + 1
        End If
    Next r
    EligibleFamilies = n
End Function

' families with no assessment row at all
Function FamiliesNeverAssessed(fam, asr) As Long
    Dim cFid As Integer, cAF As Integer, r As Long, r2 As Long, n As Long, hit As Boolean
    If IsNull(fam) Then Exit Function
    cFid = ColIx(fam, "id")
    If cFid < 0 Then Exit Function
    cAF = -1
    If Not IsNull(asr) Then cAF = ColIx(asr, "family_id")
    For r = 1 To UBound(fam)
        If CStr(fam(r)(cFid)) <> "" Then
            hit = False
            If cAF >= 0 Then
                For r2 = 1 To UBound(asr)
                    If CStr(asr(r2)(cAF)) = CStr(fam(r)(cFid)) Then hit = True : Exit For
                Next r2
            End If
            If Not hit Then n = n + 1
        End If
    Next r
    FamiliesNeverAssessed = n
End Function

' assessed families whose latest assessment is undated or older than 1 year
Function StaleAssessments(asr) As Long
    Dim cFam As Integer, cId As Integer, cDt As Integer
    Dim r As Long, r2 As Long, n As Long, best As Double, bestDate As Double, seen As String, fid As String, sc As Double
    If IsNull(asr) Then Exit Function
    cFam = ColIx(asr, "family_id") : cId = ColIx(asr, "id") : cDt = ColIx(asr, "date")
    If cFam < 0 Then Exit Function
    seen = "|"
    For r = 1 To UBound(asr)
        fid = CStr(asr(r)(cFam))
        If fid <> "" And InStr(seen, "|" & fid & "|") = 0 Then
            seen = seen & fid & "|"
            best = -1 : bestDate = 0
            For r2 = 1 To UBound(asr)
                If CStr(asr(r2)(cFam)) = fid Then
                    sc = AsrScore(asr, r2, cDt, cId)
                    If sc > best Then
                        best = sc
                        If cDt >= 0 Then bestDate = AsDateVal(asr(r2)(cDt)) Else bestDate = 0
                    End If
                End If
            Next r2
            If bestDate = 0 Then
                n = n + 1
            ElseIf CDbl(Now()) - bestDate > 365 Then
                n = n + 1
            End If
        End If
    Next r
    StaleAssessments = n
End Function

' donors with no donation dated within the last 6 months (undated rows don't count)
Function LapsedDonors(don, dn) As Long
    Dim cDid As Integer, cDon As Integer, cDt As Integer
    Dim r As Long, r2 As Long, n As Long, recent As Boolean, dv As Double
    If IsNull(don) Then Exit Function
    cDid = ColIx(don, "id")
    If cDid < 0 Then Exit Function
    cDon = -1 : cDt = -1
    If Not IsNull(dn) Then
        cDon = ColIx(dn, "donor_id") : cDt = ColIx(dn, "date")
    End If
    For r = 1 To UBound(don)
        If CStr(don(r)(cDid)) <> "" Then
            recent = False
            If cDon >= 0 And cDt >= 0 Then
                For r2 = 1 To UBound(dn)
                    If CStr(dn(r2)(cDon)) = CStr(don(r)(cDid)) Then
                        dv = AsDateVal(dn(r2)(cDt))
                        If dv > 0 Then
                            If CDbl(Now()) - dv <= 183 Then recent = True : Exit For
                        End If
                    End If
                Next r2
            End If
            If Not recent Then n = n + 1
        End If
    Next r
    LapsedDonors = n
End Function

' documents whose expiry_date is within 60 days (or already past)
Function ExpiringDocs(docg) As Long
    Dim cEx As Integer, r As Long, n As Long, dv As Double
    If IsNull(docg) Then Exit Function
    cEx = ColIx(docg, "expiry_date")
    If cEx < 0 Then Exit Function
    For r = 1 To UBound(docg)
        dv = AsDateVal(docg(r)(cEx))
        If dv > 0 Then
            If dv - CDbl(Now()) <= 60 Then n = n + 1
        End If
    Next r
    ExpiringDocs = n
End Function

' month key ("YYYY-MM") of a grid cell that is an ISO text date OR a real date
Function MonthKeyOf(v) As String
    If IsNumeric(v) Then
        Dim dt As Date
        dt = CDate(CDbl(v))
        MonthKeyOf = Year(dt) & "-" & Right("0" & Month(dt), 2)
    Else
        MonthKeyOf = Left(Trim(CStr(v)), 7)
    End If
End Function

' month key nBack months before the current month
Function MonthKeyN(nBack As Integer) As String
    Dim yy As Integer, mo As Integer
    yy = Year(Now()) : mo = Month(Now()) - nBack
    Do While mo < 1
        mo = mo + 12 : yy = yy - 1
    Loop
    MonthKeyN = yy & "-" & Right("0" & mo, 2)
End Function

' monthly sum with the same inclusion rules as the totals: LYD-only (blank = LYD)
' and, when the grid has a status column, pending/failed rows excluded
Function SumByMonth(grid, sDate As String, sAmt As String, sMonth As String) As Double
    Dim cd As Integer, ca As Integer, cCur As Integer, cS As Integer, r As Long, s As Double, st As String
    If IsNull(grid) Then Exit Function
    cd = ColIx(grid, sDate) : ca = ColIx(grid, sAmt)
    If cd < 0 Or ca < 0 Then Exit Function
    cCur = ColIx(grid, "currency") : cS = ColIx(grid, "status")
    For r = 1 To UBound(grid)
        If CStr(grid(r)(cd)) <> "" And MonthKeyOf(grid(r)(cd)) = sMonth Then
            st = ""
            If cS >= 0 Then st = LCase(Trim(CStr(grid(r)(cS))))
            If st <> "pending" And st <> "failed" Then
                If IsLYDRow(grid, r, cCur) And IsNumeric(grid(r)(ca)) Then s = s + CDbl(grid(r)(ca))
            End If
        End If
    Next r
    SumByMonth = RoundMoney(s)
End Function

' active orphans that have no active sponsorship
Function UnsponsoredActive(orph, spn) As Long
    Dim cId As Integer, cAct As Integer, cOr As Integer, cSt As Integer
    Dim r As Long, r2 As Long, n As Long, hit As Boolean
    If IsNull(orph) Then Exit Function
    cId = ColIx(orph, "id") : cAct = ColIx(orph, "is_active")
    If cId < 0 Or cAct < 0 Then Exit Function
    cOr = -1 : cSt = -1
    If Not IsNull(spn) Then
        cOr = ColIx(spn, "orphan_id") : cSt = ColIx(spn, "status")
    End If
    For r = 1 To UBound(orph)
        If IsTrue(orph(r)(cAct)) Then
            hit = False
            If cOr >= 0 And cSt >= 0 Then
                For r2 = 1 To UBound(spn)
                    If CStr(spn(r2)(cOr)) = CStr(orph(r)(cId)) And LCase(Trim(CStr(spn(r2)(cSt)))) = "active" Then
                        hit = True : Exit For
                    End If
                Next r2
            End If
            If Not hit Then n = n + 1
        End If
    Next r
    UnsponsoredActive = n
End Function

Sub RefreshView()
    On Error GoTo FailRefresh
    RecalcEligibility()   ' cascade FIRST so the grids below read fresh values

    Dim fam, orph, vol, don, spn, dn, dsb, asr, per, docg
    fam = Grid("families") : orph = Grid("orphans") : vol = Grid("volunteers") : don = Grid("donors")
    spn = Grid("sponsorships") : dn = Grid("donations") : dsb = Grid("disbursements") : asr = Grid("assessments")
    per = Grid("persons") : docg = Grid("documents")

    Dim income As Double, expenses As Double, na As Long
    income = SumCol(asr, "salary") + SumCol(asr, "side_income") + SumCol(asr, "gov_support_daman") + SumCol(asr, "gov_support_tadamun") + SumCol(asr, "gov_support_child")
    expenses = SumCol(asr, "rent") + SumCol(asr, "utilities") + SumCol(asr, "food") + SumCol(asr, "education") + SumCol(asr, "health") + SumCol(asr, "other_expenses")
    na = CountRows(asr)

    Dim oView As Object, oVM As Object, n As Long, r As Long, m As String, nRow As Long, v As Double
    oView = SheetByName("view_dashboards") : oVM = SheetByName("_view_meta")
    If IsNull(oView) Or IsNull(oVM) Then Exit Sub
    n = LastRow(oVM)
    Dim trendStart As Long, trendRows As Long
    trendStart = -1 : trendRows = 0
    For r = 1 To n
        m = oVM.getCellByPosition(0, r).getString()
        If m = "trend_start" Then
            trendStart = CLng(oVM.getCellByPosition(1, r).getValue())
        ElseIf m = "trend_rows" Then
            trendRows = CLng(oVM.getCellByPosition(1, r).getValue())
        ElseIf m <> "" Then
            nRow = CLng(oVM.getCellByPosition(1, r).getValue())
            Select Case m
                Case "families" : v = CountRows(fam)
                Case "orphans" : v = CountRows(orph)
                Case "orphans_active" : v = CountTrue(orph, "is_active")
                Case "orphans_adults" : v = CountTrue(orph, "is_adult")
                Case "orphans_minors" : v = CountRows(orph) - CountTrue(orph, "is_adult")
                Case "volunteers" : v = CountRows(vol)
                Case "donors" : v = CountRows(don)
                Case "active_sponsorships" : v = CountStr(spn, "status", "active")
                Case "orphans_unsponsored" : v = UnsponsoredActive(orph, spn)
                Case "turning_18" : v = TurningEighteen(orph, per)
                Case "expiring_kafala" : v = ExpiringKafala(spn)
                Case "docs_expiring" : v = ExpiringDocs(docg)
                Case "fam_never_assessed" : v = FamiliesNeverAssessed(fam, asr)
                Case "fam_stale_assess" : v = StaleAssessments(asr)
                Case "donors_lapsed" : v = LapsedDonors(don, dn)
                Case "families_eligible" : v = EligibleFamilies(asr)
                Case "elig_threshold" : v = EligThreshold()
                Case "donations_total" : v = SumMoneyLYD(dn, "amount")
                Case "disbursed_total" : v = DisbursedTotal(dsb)
                Case "balance" : v = SumMoneyLYD(dn, "amount") - DisbursedTotal(dsb)
                Case "committed_kafala" : v = SumWhereStr(spn, "amount", "status", "active")
                Case "disb_pending" : v = SumWhereStr(dsb, "amount", "status", "pending")
                Case "fx_excluded" : v = NonLYD(dn) + NonLYD(dsb) + NonLYD(spn)
                Case "hh_income" : v = income
                Case "hh_expenses" : v = expenses
                Case "avg_net" : If na > 0 Then v = (income - expenses) / na Else v = 0
                Case "spons_yearly" : v = CountNum(spn, "sponsorship_type_id", LookupIdByName("sponsorship_types", "yearly"))
                Case "spons_monthly" : v = CountNum(spn, "sponsorship_type_id", LookupIdByName("sponsorship_types", "monthly"))
                Case "spons_onetime" : v = CountNum(spn, "sponsorship_type_id", LookupIdByName("sponsorship_types", "1-time"))
                Case "spons_other" : v = CountRows(spn) - CountNum(spn, "sponsorship_type_id", LookupIdByName("sponsorship_types", "yearly")) - CountNum(spn, "sponsorship_type_id", LookupIdByName("sponsorship_types", "monthly")) - CountNum(spn, "sponsorship_type_id", LookupIdByName("sponsorship_types", "1-time"))
                Case "fam_active" : v = CountStr(fam, "status", "active")
                Case "fam_inactive" : v = CountStr(fam, "status", "inactive")
                Case "fam_completed" : v = CountStr(fam, "status", "completed")
                Case "cash" : v = SumWhereNum(dn, "amount", "deposit_type_id", LookupIdByName("deposit_types", "cash"))
                Case "bank_transfer" : v = SumWhereNum(dn, "amount", "deposit_type_id", LookupIdByName("deposit_types", "bank transfer"))
                Case "method_other" : v = SumMoneyLYD(dn, "amount") - SumWhereNum(dn, "amount", "deposit_type_id", LookupIdByName("deposit_types", "cash")) - SumWhereNum(dn, "amount", "deposit_type_id", LookupIdByName("deposit_types", "bank transfer"))
                Case Else : v = 0
            End Select
            oView.getCellByPosition(2, nRow).setValue(v)
        End If
    Next r

    ' ---- monthly in/out trend (oldest month first) ----
    If trendStart >= 0 And trendRows > 0 Then
        Dim tIx As Integer, ky As String, tRow As Long
        For tIx = trendRows - 1 To 0 Step -1
            ky = MonthKeyN(tIx)
            tRow = trendStart + (trendRows - 1 - tIx)
            oView.getCellByPosition(1, tRow).setString(ky)
            oView.getCellByPosition(2, tRow).setValue(SumByMonth(dn, "date", "amount", ky))
            oView.getCellByPosition(3, tRow).setValue(SumByMonth(dsb, "payment_date", "amount", ky))
        Next tIx
    End If

    RefreshFollowup fam, orph, spn, don, dn, asr, per, docg

    oView.getCellByPosition(1, 1).setString("آخر تحديث " & NowStr() & "   |   يتحدّث تلقائياً عند كل حفظ وفتح   |   auto-refreshes on save/open")
    oView.getCellByPosition(1, 1).CharColor = RGB(255, 255, 255)
    Exit Sub
FailRefresh:
    ' no dialog (runs on every open/save) — surface the error on the dashboard
    Dim sErr As String, nErrLine As Long, oV2 As Object
    sErr = Error$ : nErrLine = Erl
    On Error Resume Next
    oV2 = SheetByName("view_dashboards")
    If Not IsNull(oV2) Then
        oV2.getCellByPosition(1, 1).setString("⚠ فشل تحديث اللوحة: " & sErr & "  [سطر " & nErrLine & "]   |   dashboard refresh FAILED: " & sErr)
        oV2.getCellByPosition(1, 1).CharColor = RGB(231, 76, 60)
    End If
End Sub

Sub Open_Event(Optional oEvent)
    On Error Resume Next
    RefreshView()
End Sub

' ---------- per-sheet find: jump to the row or say it does not exist ----------
Sub FindInSheet()
    On Error GoTo FailFind
    Dim oSh As Object, q As String, lq As String, g, r As Long, c As Integer
    oSh = ThisComponent.CurrentController.ActiveSheet
    q = Trim(InputBox("اكتب المعرف أو النص الذي تبحث عنه في هذه الورقة:", "بحث في الورقة"))
    If q = "" Then Exit Sub
    g = Grid(Canon(oSh.Name))
    If IsNull(g) Then
        MsgBox "لا توجد بيانات في هذه الورقة", 48, "Kahatayn"
        Exit Sub
    End If
    lq = LCase(q)
    If IsNumeric(q) Then
        For r = 1 To UBound(g)
            If CStr(g(r)(0)) = q Then GoTo FoundRow
        Next r
    End If
    For r = 1 To UBound(g)
        For c = 0 To UBound(g(r))
            If InStr(LCase(CStr(g(r)(c))), lq) > 0 Then GoTo FoundRow
        Next c
    Next r
    MsgBox "لا توجد نتيجة لـ '" & q & "' في هذه الورقة", 48, "Kahatayn"
    Exit Sub
FoundRow:
    ThisComponent.CurrentController.select(oSh.getCellRangeByPosition(0, r, UBound(g(0)), r))
    Exit Sub
FailFind:
    MsgBox "فشل البحث: " & Error$ & "  [سطر " & Erl & "]", 16, "Kahatayn"
End Sub

' open the record of the selected row (search + followup sheets: col A = sheet, col B = id)
Sub GoToResult()
    On Error GoTo FailGo
    Dim oS As Object, oSel As Object, r As Long, sSheet As String, sId As String
    Dim oT As Object, tRow As Long
    oS = ThisComponent.CurrentController.ActiveSheet
    oSel = ThisComponent.CurrentController.Selection
    r = oSel.RangeAddress.StartRow
    sSheet = oS.getCellByPosition(0, r).getString()
    sId = oS.getCellByPosition(1, r).getString()
    oT = Nothing
    If sSheet <> "" Then oT = SheetByName(sSheet)
    If IsNull(oT) Then
        MsgBox "اختر صف نتيجة من الجدول أولاً ثم اضغط فتح السجل", 48, "Kahatayn"
        Exit Sub
    End If
    ThisComponent.CurrentController.setActiveSheet(oT)
    tRow = FindRowById(oT, sId)
    If tRow < 0 Then tRow = 0
    ThisComponent.CurrentController.select(oT.getCellRangeByPosition(0, tRow, LastCol(oT), tRow))
    Exit Sub
FailGo:
    MsgBox "تعذر فتح السجل: " & Error$ & "  [سطر " & Erl & "]", 16, "Kahatayn"
End Sub

Sub GoToFollowup()
    Dim oFu As Object
    oFu = SheetByName("followup")
    If Not IsNull(oFu) Then ThisComponent.CurrentController.setActiveSheet(oFu)
End Sub

Function PersonNameOf(per, sPid As String) As String
    Dim cIdx As Integer, cFn As Integer, cLn As Integer, r As Long
    If IsNull(per) Or sPid = "" Then Exit Function
    cIdx = ColIx(per, "id") : cFn = ColIx(per, "first_name") : cLn = ColIx(per, "last_name")
    If cIdx < 0 Then Exit Function
    For r = 1 To UBound(per)
        If CStr(per(r)(cIdx)) = sPid Then
            PersonNameOf = Trim(CStr(per(r)(cFn)) & " " & CStr(per(r)(cLn)))
            Exit Function
        End If
    Next r
End Function

Function FamilyCodeOf(fam, sFid As String) As String
    Dim cIdx As Integer, cCode As Integer, r As Long
    If IsNull(fam) Or sFid = "" Then Exit Function
    cIdx = ColIx(fam, "id") : cCode = ColIx(fam, "family_code")
    If cIdx < 0 Or cCode < 0 Then Exit Function
    For r = 1 To UBound(fam)
        If CStr(fam(r)(cIdx)) = sFid Then
            FamilyCodeOf = CStr(fam(r)(cCode))
            Exit Function
        End If
    Next r
End Function

Function OrphanNameOf(orph, per, sOid As String) As String
    Dim cIdx As Integer, cPer As Integer, r As Long
    If IsNull(orph) Or sOid = "" Then Exit Function
    cIdx = ColIx(orph, "id") : cPer = ColIx(orph, "person_id")
    If cIdx < 0 Or cPer < 0 Then Exit Function
    For r = 1 To UBound(orph)
        If CStr(orph(r)(cIdx)) = sOid Then
            OrphanNameOf = PersonNameOf(per, CStr(orph(r)(cPer)))
            Exit Function
        End If
    Next r
End Function

Sub FuRow(oFu As Object, ByRef nRw As Long, sSheet As String, sId As String, sAlert As String, sDesc As String, sDetail As String)
    If nRw > 500 Then Exit Sub
    oFu.getCellByPosition(0, nRw).setString(sSheet)
    oFu.getCellByPosition(1, nRw).setString(sId)
    oFu.getCellByPosition(2, nRw).setString(sAlert)
    oFu.getCellByPosition(3, nRw).setString(sDesc)
    oFu.getCellByPosition(4, nRw).setString(sDetail)
    nRw = nRw + 1
End Sub

' fill the followup sheet with the actual records behind each ALERT count
Sub RefreshFollowup(fam, orph, spn, don, dn, asr, per, docg)
    Dim oFu As Object, nRw As Long, r As Long, r2 As Long
    oFu = SheetByName("followup")
    If IsNull(oFu) Then Exit Sub
    oFu.getCellRangeByName("A4:E1000").clearContents(7)
    nRw = 3

    ' 1) orphans turning 18 soon
    Dim cAct As Integer, cAd As Integer, cPid As Integer, cOid As Integer, cBd As Integer, cPI As Integer
    Dim bd As Double, agev As Double
    If Not IsNull(orph) And Not IsNull(per) Then
        cAct = ColIx(orph, "is_active") : cAd = ColIx(orph, "is_adult") : cPid = ColIx(orph, "person_id")
        cOid = ColIx(orph, "id") : cBd = ColIx(per, "birth_date") : cPI = ColIx(per, "id")
        If cAct >= 0 And cAd >= 0 And cPid >= 0 And cBd >= 0 And cPI >= 0 Then
            For r = 1 To UBound(orph)
                If IsTrue(orph(r)(cAct)) And Not IsTrue(orph(r)(cAd)) Then
                    For r2 = 1 To UBound(per)
                        If CStr(per(r2)(cPI)) = CStr(orph(r)(cPid)) Then
                            bd = AsDateVal(per(r2)(cBd))
                            If bd > 0 Then
                                agev = (CDbl(Now()) - bd) / 365.25
                                If agev >= 17.5 Then
                                    FuRow oFu, nRw, "orphans", CStr(orph(r)(cOid)), "يبلغ 18 قريباً", PersonNameOf(per, CStr(orph(r)(cPid))), "العمر الحالي: " & Format(agev, "0.0") & " سنة"
                                End If
                            End If
                            Exit For
                        End If
                    Next r2
                End If
            Next r
        End If
    End If

    ' 2) active orphans without an active kafala
    Dim cSpO As Integer, cSpS As Integer, hit As Boolean
    If Not IsNull(orph) Then
        cAct = ColIx(orph, "is_active") : cOid = ColIx(orph, "id")
        cSpO = -1 : cSpS = -1
        If Not IsNull(spn) Then
            cSpO = ColIx(spn, "orphan_id") : cSpS = ColIx(spn, "status")
        End If
        If cAct >= 0 And cOid >= 0 Then
            For r = 1 To UBound(orph)
                If IsTrue(orph(r)(cAct)) Then
                    hit = False
                    If cSpO >= 0 And cSpS >= 0 Then
                        For r2 = 1 To UBound(spn)
                            If CStr(spn(r2)(cSpO)) = CStr(orph(r)(cOid)) And LCase(Trim(CStr(spn(r2)(cSpS)))) = "active" Then
                                hit = True : Exit For
                            End If
                        Next r2
                    End If
                    If Not hit Then FuRow oFu, nRw, "orphans", CStr(orph(r)(cOid)), "بلا كفيل", OrphanNameOf(orph, per, CStr(orph(r)(cOid))), "يحتاج كفالة نشطة"
                End If
            Next r
        End If
    End If

    ' 3) active kafalas expiring within 60 days
    Dim cEd As Integer, cSpI As Integer, endv As Double
    If Not IsNull(spn) Then
        cSpS = ColIx(spn, "status") : cEd = ColIx(spn, "end_date")
        cSpI = ColIx(spn, "id") : cSpO = ColIx(spn, "orphan_id")
        If cSpS >= 0 And cEd >= 0 And cSpI >= 0 Then
            For r = 1 To UBound(spn)
                If LCase(Trim(CStr(spn(r)(cSpS)))) = "active" Then
                    endv = AsDateVal(spn(r)(cEd))
                    If endv > 0 Then
                        If endv - CDbl(Now()) <= 60 Then
                            FuRow oFu, nRw, "sponsorships", CStr(spn(r)(cSpI)), "كفالة تنتهي قريباً", OrphanNameOf(orph, per, CStr(spn(r)(cSpO))), "تاريخ الانتهاء: " & CStr(spn(r)(cEd))
                        End If
                    End If
                End If
            Next r
        End If
    End If

    ' 4) documents expiring within 60 days
    Dim cEx As Integer, cDcI As Integer, cRef As Integer, sRef As String
    If Not IsNull(docg) Then
        cEx = ColIx(docg, "expiry_date") : cDcI = ColIx(docg, "id") : cRef = ColIx(docg, "reference")
        If cEx >= 0 And cDcI >= 0 Then
            For r = 1 To UBound(docg)
                endv = AsDateVal(docg(r)(cEx))
                If endv > 0 Then
                    If endv - CDbl(Now()) <= 60 Then
                        sRef = ""
                        If cRef >= 0 Then sRef = CStr(docg(r)(cRef))
                        FuRow oFu, nRw, "documents", CStr(docg(r)(cDcI)), "مستند ينتهي قريباً", sRef, "تاريخ الانتهاء: " & CStr(docg(r)(cEx))
                    End If
                End If
            Next r
        End If
    End If

    ' 5) families never assessed + 6) stale latest assessment
    Dim cFid As Integer, cAF As Integer, cADt As Integer, cAId As Integer
    Dim best As Double, bestDate As Double, sc As Double, seenFam As Boolean
    If Not IsNull(fam) Then
        cFid = ColIx(fam, "id")
        cAF = -1 : cADt = -1 : cAId = -1
        If Not IsNull(asr) Then
            cAF = ColIx(asr, "family_id") : cADt = ColIx(asr, "date") : cAId = ColIx(asr, "id")
        End If
        If cFid >= 0 Then
            For r = 1 To UBound(fam)
                If CStr(fam(r)(cFid)) <> "" Then
                    seenFam = False : best = -1 : bestDate = 0
                    If cAF >= 0 Then
                        For r2 = 1 To UBound(asr)
                            If CStr(asr(r2)(cAF)) = CStr(fam(r)(cFid)) Then
                                seenFam = True
                                sc = AsrScore(asr, r2, cADt, cAId)
                                If sc > best Then
                                    best = sc
                                    If cADt >= 0 Then bestDate = AsDateVal(asr(r2)(cADt)) Else bestDate = 0
                                End If
                            End If
                        Next r2
                    End If
                    If Not seenFam Then
                        FuRow oFu, nRw, "families", CStr(fam(r)(cFid)), "أسرة بلا تقييم", FamilyCodeOf(fam, CStr(fam(r)(cFid))), "لم تُقيَّم بعد"
                    ElseIf bestDate = 0 Then
                        FuRow oFu, nRw, "families", CStr(fam(r)(cFid)), "تقييم قديم", FamilyCodeOf(fam, CStr(fam(r)(cFid))), "آخر تقييم بدون تاريخ"
                    ElseIf CDbl(Now()) - bestDate > 365 Then
                        FuRow oFu, nRw, "families", CStr(fam(r)(cFid)), "تقييم قديم", FamilyCodeOf(fam, CStr(fam(r)(cFid))), "آخر تقييم منذ أكثر من سنة"
                    End If
                End If
            Next r
        End If
    End If

    ' 7) donors with no dated donation in the last 6 months
    Dim cDid As Integer, cDPer As Integer, cDnD As Integer, cDnDt As Integer
    Dim recent As Boolean, dv As Double, lastd As Double, sLast As String
    If Not IsNull(don) Then
        cDid = ColIx(don, "id") : cDPer = ColIx(don, "person_id")
        cDnD = -1 : cDnDt = -1
        If Not IsNull(dn) Then
            cDnD = ColIx(dn, "donor_id") : cDnDt = ColIx(dn, "date")
        End If
        If cDid >= 0 Then
            For r = 1 To UBound(don)
                If CStr(don(r)(cDid)) <> "" Then
                    recent = False : lastd = 0
                    If cDnD >= 0 And cDnDt >= 0 Then
                        For r2 = 1 To UBound(dn)
                            If CStr(dn(r2)(cDnD)) = CStr(don(r)(cDid)) Then
                                dv = AsDateVal(dn(r2)(cDnDt))
                                If dv > lastd Then lastd = dv
                                If dv > 0 Then
                                    If CDbl(Now()) - dv <= 183 Then recent = True
                                End If
                            End If
                        Next r2
                    End If
                    If Not recent Then
                        If lastd > 0 Then sLast = "آخر تبرع: " & Format(CDate(lastd), "YYYY-MM-DD") Else sLast = "لا يوجد تبرع مؤرَّخ"
                        FuRow oFu, nRw, "donors", CStr(don(r)(cDid)), "متبرع غير نشط", PersonNameOf(per, CStr(don(r)(cDPer))), sLast
                    End If
                End If
            Next r
        End If
    End If

    If nRw = 3 Then
        oFu.getCellByPosition(3, 3).setString("لا توجد تنبيهات — كل شيء على ما يرام")
    End If
End Sub

' ---------- deep search across every data sheet ----------
Sub SearchAll()
    On Error GoTo FailSearch
    Dim oRes As Object, q As String, lcq As String, nm() As String
    Dim k As Integer, outRow As Long, hits As Long, capped As Boolean
    Dim cn As String, g, r As Long, c As Integer, v As String, msg As String
    oRes = SheetByName("search")
    If IsNull(oRes) Then Exit Sub
    q = Trim(oRes.getCellByPosition(1, 2).getString())
    oRes.getCellRangeByName("A7:E100000").clearContents(7)
    If q = "" Then
        oRes.getCellByPosition(1, 3).setString("Enter a term above, then click Search.  |  اكتب كلمة ثم اضغط بحث")
        Exit Sub
    End If
    lcq = LCase(q)
    nm = ThisComponent.getSheets().getElementNames()
    outRow = 6 : hits = 0 : capped = False
    For k = 0 To UBound(nm)
        cn = Canon(nm(k))
        If Left(cn, 6) <> "input_" And Left(cn, 1) <> "_" And cn <> "view_dashboards" And cn <> "search" And cn <> "guide" And cn <> "followup" Then
            g = Grid(nm(k))
            If Not IsNull(g) Then
                For r = 1 To UBound(g)
                    For c = 0 To UBound(g(r))
                        v = CStr(g(r)(c))
                        If v <> "" And InStr(LCase(v), lcq) > 0 Then
                            oRes.getCellByPosition(0, outRow).setString(nm(k))
                            oRes.getCellByPosition(1, outRow).setString(CStr(g(r)(0)))
                            oRes.getCellByPosition(2, outRow).setString(CStr(g(0)(c)))
                            oRes.getCellByPosition(3, outRow).setString(v)
                            outRow = outRow + 1 : hits = hits + 1
                            If hits >= 500 Then capped = True
                        End If
                        If capped Then Exit For
                    Next c
                    If capped Then Exit For
                Next r
            End If
        End If
        If capped Then Exit For
    Next k
    msg = "عدد النتائج: " & hits & "   |   Found " & hits & " match(es) for '" & q & "'"
    If capped Then msg = msg & "   (أول 500 | first 500)"
    oRes.getCellByPosition(1, 3).setString(msg)
    Exit Sub
FailSearch:
    MsgBox "فشل البحث: " & Error$ & "  [سطر " & Erl & "]" & Chr(10) & "Search failed: " & Error$, 16, "Kahatayn"
End Sub
'''


def build_basic(keys):
    wraps = []
    for k in keys:
        wraps.append('Sub Save_%s()\n    SubmitForm("%s")\nEnd Sub\n\n'
                     'Sub Del_%s()\n    DeleteRecord("%s")\nEnd Sub\n\n'
                     'Sub Clear_%s()\n    ClearForm("%s")\nEnd Sub\n\n'
                     'Sub Load_%s()\n    LoadForm("%s")\nEnd Sub'
                     % (k, k, k, k, k, k, k, k))
    return BASIC_ENGINE + "\n" + "\n\n".join(wraps) + "\n"


def inject_basic(doc, source):
    libs = doc.BasicLibraries
    if not libs.hasByName("KahataynForms"):
        libs.createLibrary("KahataynForms")
    else:
        libs.loadLibrary("KahataynForms")
    lib = libs.getByName("KahataynForms")
    if lib.hasByName("Engine"):
        lib.replaceByName("Engine", source)
    else:
        lib.insertByName("Engine", source)


# ============================================================ cell validation
def set_input_validation(cell, ftype, target, options):
    """Dropdown list on select/bool cells + input-help messages on link/date cells.
    Selects block wrong entries; bools don't (the engine's IsTrue also accepts
    yes/no/true), links can't (id OR code OR name are all valid)."""
    lst, blocking, title, msg = None, False, "", ""
    if ftype == "select" and options:
        lst, blocking = list(options), True
        msg = "Choose one:  " + " / ".join(lst)
    elif ftype == "bool":
        lst = ["1", "0"]
        title = "1 = yes | نعم    0 = no | لا"
    elif ftype == "link" and target:
        title = target
        msg = "معرف أو رمز أو اسم  |  Enter an id, a code, or a name"
    elif ftype == "date":
        msg = "YYYY-MM-DD"
    elif ftype == "id":
        title = "Load | تحميل"
        msg = ("اكتب المعرف أو الرمز أو الاسم ثم اضغط تحميل  |  "
               "Type an id, a code, or a name, then click Load")
    else:
        return
    val = cell.Validation
    if lst:
        val.Type = uno.Enum("com.sun.star.sheet.ValidationType", "LIST")
        val.ShowList = 1                       # unsorted dropdown
        val.setFormula1(";".join('"%s"' % o for o in lst))
        val.ShowErrorMessage = blocking
        if blocking:
            val.ErrorTitle = "Kahatayn"
            val.ErrorMessage = "Choose one of:  " + " / ".join(lst)
    if title or msg:
        val.ShowInputMessage = True
        val.InputTitle = title
        val.InputMessage = msg
    cell.Validation = val


# ============================================================ render input sheet
def render_sheet(doc, sheet, sheet_name, spec, keys, meta, meta_row):
    sheet.getCellRangeByName("A1:BZ400").merge(False)   # drop merges from a prior build
    tc = sheet.getCellByPosition(0, 0)
    tc.setString("كهاتين — %s" % INPUT_TITLE_AR.get(sheet_name, sheet_name))
    tc.CharWeight = 150
    tc.CharHeight = 13
    band_top = 2
    for band_start in range(0, len(keys), FORMS_PER_BAND):
        band = keys[band_start:band_start + FORMS_PER_BAND]
        max_rows = 0
        for slot, key in enumerate(band):
            f = spec[key]
            fields = f["fields"]
            lc = slot * SLOT_COLS
            ic = lc + 1
            h = sheet.getCellByPosition(lc, band_top)
            h.setString(f["title_ar"])
            h.CellBackColor = HEADER_BG
            h.CharColor = 0xFFFFFF
            h.CharWeight = 150
            h.IsTextWrapped = True
            # span the header across label+input so long titles fit
            sheet.getCellRangeByPosition(lc, band_top, ic, band_top).merge(True)
            rows = [("id", "المعرف — تحميل/تعديل/حذف", "id", "", 0, None)]
            for fld in fields:
                if (key, fld["name"]) in COMPUTED_FIELDS:
                    continue                       # engine computes it; never typed
                rows.append((fld["name"], fld["label_ar"],
                             fld["type"], fld.get("target", ""),
                             1 if fld.get("required") else 0, fld.get("options")))
            for i, (fname, label, ftype, target, required, options) in enumerate(rows):
                row = band_top + 1 + i
                sheet.getCellByPosition(lc, row).setString(label)
                in_cell = sheet.getCellByPosition(ic, row)
                in_cell.CellBackColor = INPUT_BG
                set_input_validation(in_cell, ftype, target, options)
                meta.getCellByPosition(0, meta_row).setString(key)
                meta.getCellByPosition(1, meta_row).setString(fname)
                meta.getCellByPosition(2, meta_row).setString(f["table"])
                meta.getCellByPosition(3, meta_row).setString(sheet_name)
                meta.getCellByPosition(4, meta_row).setString(ftype)
                meta.getCellByPosition(5, meta_row).setValue(row)
                meta.getCellByPosition(6, meta_row).setValue(ic)
                meta.getCellByPosition(7, meta_row).setString(target)
                meta.getCellByPosition(8, meta_row).setValue(required)
                meta_row += 1
            btn_row = band_top + 1 + len(rows)
            # 2x2 grid; second row +2 so the 7mm-tall buttons don't overlap
            add_button(doc, sheet, "btn_load_" + key, "تحميل",
                       sheet.getCellByPosition(lc, btn_row), 0x2980B9, "Load_" + key)
            add_button(doc, sheet, "btn_save_" + key, "حفظ",
                       sheet.getCellByPosition(ic, btn_row), 0x27AE60, "Save_" + key)
            add_button(doc, sheet, "btn_clear_" + key, "مسح",
                       sheet.getCellByPosition(lc, btn_row + 2), CLEAR_BG, "Clear_" + key)
            add_button(doc, sheet, "btn_del_" + key, "⚠ حذف",
                       sheet.getCellByPosition(ic, btn_row + 2), 0xC0392B, "Del_" + key)
            max_rows = max(max_rows, len(rows))
        band_top = band_top + 1 + max_rows + 5   # room for the two button rows
    # widths
    cols = sheet.getColumns()
    for slot in range(FORMS_PER_BAND):
        cols.getByIndex(slot * SLOT_COLS).Width = 5200
        cols.getByIndex(slot * SLOT_COLS + 1).Width = 4200
        cols.getByIndex(slot * SLOT_COLS + 2).Width = 500
    return meta_row


def ensure_zebra_style(doc):
    styles = doc.getStyleFamilies().getByName("CellStyles")
    if not styles.hasByName("KahataynZebra"):
        st = doc.createInstance("com.sun.star.style.CellStyle")
        styles.insertByName("KahataynZebra", st)
    styles.getByName("KahataynZebra").setPropertyValue("CellBackColor", 0xEAF2F8)


def style_db_sheets(doc):
    """Readability pass over the DB/lookup sheets: styled frozen header row,
    zebra row banding, auto-fit columns, and a per-sheet find button."""
    app = {"view_dashboards", "input_dashboards", "search", "guide", "followup",
           "_form_meta", "_view_meta", "_fk_meta", "_id_seq"}
    ensure_zebra_style(doc)
    ctrl = doc.getCurrentController()
    op_formula = uno.Enum("com.sun.star.sheet.ConditionOperator", "FORMULA")
    for nm in list(doc.getSheets().ElementNames):
        eng = _canon(nm)
        if eng in app or eng.startswith("input_") or eng.startswith("_"):
            continue
        sh = doc.getSheets().getByName(nm)
        cur = sh.createCursor()
        cur.gotoEndOfUsedArea(False)
        lastc = cur.RangeAddress.EndColumn
        hdr = sh.getCellRangeByPosition(0, 0, lastc, 0)
        hdr.CellBackColor = HEADER_BG
        hdr.CharColor = 0xFFFFFF
        hdr.CharWeight = 150
        for c in range(lastc + 1):
            sh.getColumns().getByIndex(c).OptimalWidth = True
        band = sh.getCellRangeByPosition(0, 1, lastc, 1999)
        cf = band.ConditionalFormat
        cf.clear()
        cf.addNew((_pv("Operator", op_formula),
                   _pv("Formula1", "ISEVEN(ROW())"),
                   _pv("StyleName", "KahataynZebra")))
        band.ConditionalFormat = cf
        # find button + frozen header
        old = None
        try:
            old = sh.DrawPage
            for i in range(old.Count - 1, -1, -1):
                shp = old.getByIndex(i)
                if getattr(shp, "Name", "") == "btn_find_" + eng:
                    old.remove(shp)
        except Exception:
            pass
        add_button(doc, sh, "btn_find_" + eng, "بحث",
                   sh.getCellByPosition(lastc + 2, 0), 0x2980B9, "FindInSheet")
        try:
            ctrl.setActiveSheet(sh)
            ctrl.freezeAtPosition(0, 1)
        except Exception:
            pass


# ============================================================ charts
def add_view_chart(v, name, a1, anchor_col, anchor_row, title,
                   columns=False, col_headers=False):
    """Embedded chart over already-laid-out value cells (macro refreshes the
    cells; the chart follows). Position comes from an anchor CELL so the rect
    lives in the sheet's actual (RTL-mirrored) coordinate space — absolute x
    constants land off-view on RTL sheets. columns=True -> vertical columns,
    else horizontal bars (long bilingual labels read better horizontally)."""
    pos = v.getCellByPosition(anchor_col, anchor_row).Position
    rect = UnoRectangle()
    rect.X, rect.Y, rect.Width, rect.Height = pos.X, pos.Y, 11000, 6600
    addr = v.getCellRangeByName(a1).getRangeAddress()
    charts = v.Charts
    if charts.hasByName(name):
        charts.removeByName(name)
    charts.addNewByName(name, rect, (addr,), col_headers, True)
    ch = charts.getByName(name).getEmbeddedObject()
    diag = ch.createInstance("com.sun.star.chart.BarDiagram")
    diag.Vertical = not columns
    ch.setDiagram(diag)
    ch.HasMainTitle = True
    ch.Title.String = title
    ch.HasLegend = col_headers


# ============================================================ build view sheet
def build_view(doc):
    v = get_or_add_sheet(doc, "view_dashboards")
    charts = v.Charts
    for nm in list(charts.ElementNames):
        charts.removeByName(nm)
    clear_controls(v)
    clear_cells(v)
    vm = get_or_add_sheet(doc, "_view_meta")
    clear_cells(vm, "A1:B400")
    vm.getCellByPosition(0, 0).setString("metric")
    vm.getCellByPosition(1, 0).setString("row")
    try:
        mk = money_key(doc)
    except Exception:
        mk = None
    row = 0
    vmrow = 1
    mrows = {}                      # metric key -> sheet row (for chart ranges)
    for entry in VIEW_ROWS:
        kind = entry[0]
        if kind == "title":
            c = v.getCellByPosition(1, row)
            c.setString(aronly(entry[1]))
            c.CharWeight = 150
            c.CharHeight = 16
            c.CharColor = 0xFFFFFF
            c.CellBackColor = TITLE_BG
        elif kind == "refresh":
            c = v.getCellByPosition(1, row)
            c.setString("(refresh pending — click Refresh)")
            c.CharPosture = 2  # italic
            c.CellBackColor = 0x5D6D7E
            c.CharColor = 0xFFFFFF
        elif kind == "section":
            c = v.getCellByPosition(1, row)
            c.setString(aronly(entry[1]))
            c.CharWeight = 150
            c.CharColor = 0xFFFFFF
            c.CellBackColor = HEADER_BG
        elif kind == "metric":
            key, label = entry[1], entry[2]
            v.getCellByPosition(1, row).setString(aronly(label))
            vc = v.getCellByPosition(2, row)
            vc.CharWeight = 150
            if mk is not None and key in MONEY_METRICS:
                vc.NumberFormat = mk
            if key in ALERT_METRICS:
                vc.CellBackColor = 0xFDEBD0
            vm.getCellByPosition(0, vmrow).setString(key)
            vm.getCellByPosition(1, vmrow).setValue(row)
            vmrow += 1
            mrows[key] = row
        row += 1

    # ---- monthly in/out trend table (RefreshView fills the values) ----
    row += 1
    c = v.getCellByPosition(1, row)
    c.setString("آخر %d أشهر (د.ل)" % TREND_MONTHS)
    c.CharWeight = 150
    c.CharColor = 0xFFFFFF
    c.CellBackColor = HEADER_BG
    row += 1
    trend_hdr = row
    for j, h in enumerate(["الشهر", "تبرعات واردة", "مصروفات منفذة"]):
        hc = v.getCellByPosition(1 + j, row)
        hc.setString(h)
        hc.CharWeight = 150
        hc.CellBackColor = 0xD5DBDB
    trend_start = row + 1
    if mk is not None:
        for tr in range(trend_start, trend_start + TREND_MONTHS):
            v.getCellByPosition(2, tr).NumberFormat = mk
            v.getCellByPosition(3, tr).NumberFormat = mk
    vm.getCellByPosition(0, vmrow).setString("trend_start")
    vm.getCellByPosition(1, vmrow).setValue(trend_start)
    vmrow += 1
    vm.getCellByPosition(0, vmrow).setString("trend_rows")
    vm.getCellByPosition(1, vmrow).setValue(TREND_MONTHS)
    vmrow += 1

    vm.IsVisible = False
    # column widths + title/refresh merges
    v.getColumns().getByIndex(1).Width = 7200
    v.getColumns().getByIndex(2).Width = 3200
    v.getColumns().getByIndex(3).Width = 3200

    # ---- charts over the metric cells, anchored at column F cells so the
    # rects live in RTL coordinate space (1-based A1 rows = 0-based row + 1)
    add_view_chart(v, "chart_spons",
                   "B%d:C%d" % (mrows["spons_yearly"] + 1, mrows["spons_onetime"] + 1),
                   5, 3, "الكفالات حسب النوع")
    add_view_chart(v, "chart_family",
                   "B%d:C%d" % (mrows["fam_active"] + 1, mrows["fam_completed"] + 1),
                   5, 18, "الأسر حسب الحالة")
    add_view_chart(v, "chart_method",
                   "B%d:C%d" % (mrows["cash"] + 1, mrows["bank_transfer"] + 1),
                   5, 33, "التبرعات حسب الطريقة")
    add_view_chart(v, "chart_trend",
                   "B%d:D%d" % (trend_hdr + 1, trend_start + TREND_MONTHS),
                   5, 48, "الوارد والصادر شهرياً",
                   columns=True, col_headers=True)
    for a1 in ("B1:H1", "B2:H2"):
        v.getCellRangeByName(a1).merge(False)
        v.getCellRangeByName(a1).merge(True)
    # signpost so the charts (placed beside the metric table) get discovered
    sp = v.getCellByPosition(1, 2)
    sp.setString("الرسوم البيانية بجانب هذا الجدول ←")
    sp.CharColor = 0x5D6D7E

    # Refresh button (top-right) + drill-down shortcut beside the ALERTS section
    add_button(doc, v, "btn_refresh", "تحديث",
               v.getCellByPosition(4, 1), 0x2980B9, "RefreshView")
    add_button(doc, v, "btn_followup", "المتابعة ←",
               v.getCellByPosition(3, mrows["turning_18"] - 1), 0xE67E22,
               "GoToFollowup")


def build_search(doc):
    s = get_or_add_sheet(doc, "search")
    charts = s.Charts
    for nm in list(charts.ElementNames):
        charts.removeByName(nm)
    clear_controls(s)
    clear_cells(s)
    s.getCellRangeByName("A1:H1").merge(False)
    t = s.getCellByPosition(0, 0)
    t.setString("بحث شامل في كل البيانات")
    t.CharWeight = 150
    t.CharHeight = 15
    t.CharColor = 0xFFFFFF
    t.CellBackColor = TITLE_BG
    s.getCellRangeByName("A1:H1").merge(True)
    lbl = s.getCellByPosition(0, 2)
    lbl.setString("كلمة البحث")
    lbl.CharWeight = 150
    qb = s.getCellByPosition(1, 2)                            # B3 = the query box
    qb.CellBackColor = INPUT_BG
    st = s.getCellByPosition(1, 3)                            # B4 = status line
    st.setString("اكتب كلمة واضغط بحث — ثم اختر صف نتيجة واضغط فتح النتيجة")
    st.CharColor = 0x5D6D7E
    for i, h in enumerate(["الورقة", "المعرف", "العمود", "القيمة"]):
        c = s.getCellByPosition(i, 5)                         # header row (results below)
        c.setString(h)
        c.CharWeight = 150
        c.CellBackColor = HEADER_BG
        c.CharColor = 0xFFFFFF
    add_button(doc, s, "btn_search", "بحث", s.getCellByPosition(2, 2), 0x2980B9, "SearchAll")
    add_button(doc, s, "btn_goto", "فتح النتيجة", s.getCellByPosition(3, 2), 0x27AE60, "GoToResult")
    # zebra on the result area for readability
    ensure_zebra_style(doc)
    band = s.getCellRangeByPosition(0, 6, 3, 600)
    cf = band.ConditionalFormat
    cf.clear()
    cf.addNew((_pv("Operator", uno.Enum("com.sun.star.sheet.ConditionOperator", "FORMULA")),
               _pv("Formula1", "ISEVEN(ROW())"),
               _pv("StyleName", "KahataynZebra")))
    band.ConditionalFormat = cf
    for i, w in enumerate((4400, 3000, 4400, 12000)):
        s.getColumns().getByIndex(i).Width = w


GUIDE_LINES = [
    ("تحميل", "اكتب المعرف أو الرمز أو الاسم في خانة المعرف ثم اضغط تحميل لجلب السجل وتعديله ثم احفظ"),
    ("حفظ", "معرف فارغ = سجل جديد (بعد تأكيد) — معرف معبأ = تعديل السجل، والخانات الفارغة لا تتغير"),
    ("مسح", "يفرغ خانات النموذج فقط، لا يحذف شيئاً"),
    ("⚠ حذف", "حذف نهائي بعد تأكيد — يُمنع إذا كان السجل مستخدماً في جداول أخرى"),
    ("بحث", "زر بحث في كل ورقة بيانات ينقلك إلى الصف المطلوب، وورقة البحث الشامل تبحث في كل الأوراق — اختر صف نتيجة واضغط فتح النتيجة"),
    ("المتابعة", "ورقة متابعة التنبيهات تعرض السجلات نفسها خلف كل رقم في التنبيهات (من يبلغ 18، بلا كفيل، كفالات ومستندات تنتهي، تقييمات قديمة، متبرعون غير نشطين) — اختر صفاً واضغط فتح السجل"),
    ("الاستحقاق", "يُحسب تلقائياً: صافي دخل الأسرة ≤ الحد المكتوب في ورقة eligibility_criteria (عدّل الحد هناك)"),
    ("لوحة المؤشرات", "تتحدث تلقائياً عند كل حفظ وعند فتح الملف؛ الرسوم البيانية بجانب جدول المؤشرات"),
    ("تنبيه", "أدخل وعدّل عبر النماذج لا مباشرة في أوراق البيانات — التعديل المباشر لا يُحدّث اللوحة ولا يتحقق من الروابط"),
]


def build_followup(doc):
    """The drill-down behind the ALERT counts: RefreshView fills this sheet
    with the actual records needing attention (sheet, id, alert, who, detail);
    فتح السجل jumps straight to the record's row."""
    fu = get_or_add_sheet(doc, "followup")
    clear_controls(fu)
    clear_cells(fu)
    t = fu.getCellByPosition(0, 0)
    t.setString("متابعة التنبيهات — السجلات التي تحتاج مراجعة")
    t.CharWeight = 150
    t.CharHeight = 15
    t.CharColor = 0xFFFFFF
    t.CellBackColor = TITLE_BG
    fu.getCellRangeByName("A1:E1").merge(True)
    hint = fu.getCellByPosition(0, 1)
    hint.setString("تتحدث تلقائياً مع اللوحة — اختر صفاً ثم اضغط فتح السجل للانتقال إليه")
    hint.CharColor = 0x5D6D7E
    for i, h in enumerate(["الورقة", "المعرف", "التنبيه", "الاسم / الوصف", "التفصيل"]):
        c = fu.getCellByPosition(i, 2)
        c.setString(h)
        c.CharWeight = 150
        c.CellBackColor = HEADER_BG
        c.CharColor = 0xFFFFFF
    add_button(doc, fu, "btn_fu_goto", "فتح السجل",
               fu.getCellByPosition(5, 1), 0x27AE60, "GoToResult")
    add_button(doc, fu, "btn_fu_refresh", "تحديث",
               fu.getCellByPosition(8, 1), 0x2980B9, "RefreshView")
    ensure_zebra_style(doc)
    band = fu.getCellRangeByPosition(0, 3, 4, 600)
    cf = band.ConditionalFormat
    cf.clear()
    cf.addNew((_pv("Operator", uno.Enum("com.sun.star.sheet.ConditionOperator", "FORMULA")),
               _pv("Formula1", "ISEVEN(ROW())"),
               _pv("StyleName", "KahataynZebra")))
    band.ConditionalFormat = cf
    for i, w in enumerate((3800, 2400, 5200, 6000, 6800)):
        fu.getColumns().getByIndex(i).Width = w
    bilingual_tab(doc, "followup", SHEET_AR["followup"])


def build_guide(doc):
    g = get_or_add_sheet(doc, "guide")
    clear_controls(g)
    clear_cells(g)
    t = g.getCellByPosition(0, 0)
    t.setString("دليل الاستخدام")
    t.CharWeight = 150
    t.CharHeight = 15
    t.CharColor = 0xFFFFFF
    t.CellBackColor = TITLE_BG
    g.getCellRangeByName("A1:B1").merge(True)
    row = 2
    for head, body in GUIDE_LINES:
        hc = g.getCellByPosition(0, row)
        hc.setString(head)
        hc.CharWeight = 150
        hc.CellBackColor = 0xEAF2F8
        bc = g.getCellByPosition(1, row)
        bc.setString(body)
        bc.IsTextWrapped = True
        row += 2
    g.getColumns().getByIndex(0).Width = 4600
    g.getColumns().getByIndex(1).Width = 16000
    bilingual_tab(doc, "guide", "دليل الاستخدام")


def _pv(name, value):
    p = PropertyValue()
    p.Name = name
    p.Value = value
    return p


def set_open_event(doc):
    props = (_pv("EventType", "Script"),
             _pv("Script", "vnd.sun.star.script:KahataynForms.Engine.Open_Event"
                           "?language=Basic&location=document"))
    events = doc.getEvents()
    # replaceByName's 2nd arg is `any`; force the element type so PyUNO marshals
    # it as sequence<PropertyValue> (a bare tuple raises IllegalArgumentException).
    uno.invoke(events, "replaceByName",
               ("OnLoad", uno.Any("[]com.sun.star.beans.PropertyValue", props)))


# ============================================================ orchestrator
def build_app():
    spec = json.load(open(SPEC, encoding="utf-8"))["forms"]
    doc = connect()

    # EVERY sheet RTL, and FIRST — before any shape/chart placement. Mixed
    # LTR/RTL tabs flip the whole Calc UI per sheet; flipping after placement
    # mirrors shape coordinates off-view.
    all_sheets = doc.getSheets()
    for nm in all_sheets.ElementNames:
        sh = all_sheets.getByName(nm)
        if sh.TableLayout != 1:
            sh.TableLayout = 1

    groups = {}
    for key in spec:
        groups.setdefault(SHEET_ASSIGN.get(key, DEFAULT_SHEET), []).append(key)

    meta = get_or_add_sheet(doc, "_form_meta")
    clear_cells(meta, "A1:I3000")
    for j, h in enumerate(["form_key", "field", "table", "in_sheet", "ftype",
                           "in_row", "in_col", "fk_target", "required"]):
        meta.getCellByPosition(j, 0).setString(h)

    # eligibility_criteria is the config table for the computed is_accepted;
    # seed one editable row so the rule is live out of the box.
    # ponytail: single flat threshold; per-family-size rules (max_children) when needed
    elig = get_or_add_sheet(doc, "eligibility_criteria")
    if elig.getCellByPosition(0, 1).getString().strip() == "" \
            and elig.getCellByPosition(0, 1).getValue() == 0:
        elig.getCellByPosition(0, 1).setValue(1)          # id
        hdr = [elig.getCellByPosition(c, 0).getString().split("|")[0].strip()
               for c in range(8)]
        if "max_net_income" in hdr:
            elig.getCellByPosition(hdr.index("max_net_income"), 1).setValue(500)

    # hidden _fk_meta [child_table, fk_column, target_table] — the Basic delete
    # guard reads this; canonical_schema.FOREIGN_KEYS stays the single source
    fkm = get_or_add_sheet(doc, "_fk_meta")
    clear_cells(fkm, "A1:C200")
    for j, h in enumerate(["child_table", "fk_column", "target_table"]):
        fkm.getCellByPosition(j, 0).setString(h)
    for i, (col, (target, _tcol)) in enumerate(sorted(FOREIGN_KEYS.items()), start=1):
        child, fk_col = col.split(".")
        fkm.getCellByPosition(0, i).setString(child)
        fkm.getCellByPosition(1, i).setString(fk_col)
        fkm.getCellByPosition(2, i).setString(target)
    fkm.IsVisible = False

    # hidden _id_seq [table, last_id] — monotonic id counters seeded from the
    # current max so ids are never reused after a delete
    seq = get_or_add_sheet(doc, "_id_seq")
    if seq.getCellByPosition(0, 0).getString() != "table":
        seq.getCellByPosition(0, 0).setString("table")
        seq.getCellByPosition(1, 0).setString("last_id")
    existing = set()
    r = 1
    while seq.getCellByPosition(0, r).getString():
        existing.add(seq.getCellByPosition(0, r).getString())
        r += 1
    sheets_all = doc.getSheets()
    for nm in sheets_all.ElementNames:
        tok = _canon(nm)
        if tok.startswith(("input_", "_", "view_", "search", "guide", "followup")):
            continue
        if tok in existing:
            continue
        sh = sheets_all.getByName(nm)
        cur = sh.createCursor()
        cur.gotoEndOfUsedArea(False)
        mx = 0
        for rr in range(1, cur.RangeAddress.EndRow + 1):
            val = sh.getCellByPosition(0, rr).getValue()
            if val > mx:
                mx = val
        seq.getCellByPosition(0, r).setString(tok)
        seq.getCellByPosition(1, r).setValue(int(mx))
        r += 1
    seq.IsVisible = False

    meta_row = 1
    for sheet_name, keys in groups.items():
        s = get_or_add_sheet(doc, sheet_name)
        clear_controls(s)
        clear_cells(s)
        meta_row = render_sheet(doc, s, sheet_name, spec, keys, meta, meta_row)
    meta.IsVisible = False

    # keep the input tabs together: family sheet right after input_dashboards
    try:
        sheets = doc.getSheets()
        for nm in sheets.ElementNames:
            if nm.split("|")[0].strip() == "input_Family-الأسرة":
                sheets.moveByName(nm, 3)
                break
    except Exception as e:
        print("tab reorder skipped:", e)

    build_view(doc)
    build_search(doc)
    build_followup(doc)
    build_guide(doc)
    bilingualize_db_sheets(doc)                 # DB sheet tabs + headers -> bilingual
    style_db_sheets(doc)                        # readable tables + per-sheet find
    for eng, ar in (("view_dashboards", SHEET_AR["view_dashboards"]),
                    ("search", SHEET_AR["search"]),
                    ("input_dashboards", "الإدخال الرئيسي")):
        bilingual_tab(doc, eng, ar)             # app sheet tabs -> bilingual

    # tab order: guide, search, view, followup, inputs
    try:
        sheets = doc.getSheets()
        for nm in list(sheets.ElementNames):
            if _canon(nm) == "guide":
                sheets.moveByName(nm, 0)
                break
        for nm in list(sheets.ElementNames):
            if _canon(nm) == "followup":
                sheets.moveByName(nm, 3)
                break
        for i, tok in enumerate(("input_dashboards", "input_Family-الأسرة",
                                 "input_Donor-التبرع", "input_Utility-المرفقات")):
            for nm in list(sheets.ElementNames):
                if _canon(nm) == tok:
                    sheets.moveByName(nm, 4 + i)
                    break
    except Exception as e:
        print("tab reorder skipped:", e)

    inject_basic(doc, build_basic(list(spec.keys())))
    # compile probe: any Basic syntax error kills the WHOLE module silently at
    # runtime — fail the build loudly instead
    doc.getScriptProvider().getScript(
        "vnd.sun.star.script:KahataynForms.Engine.Ping"
        "?language=Basic&location=document").invoke((), (), ())

    # keep save feedback visible: freeze the title+status rows on input sheets
    try:
        ctrl = doc.getCurrentController()
        for sheet_name in groups:
            ctrl.setActiveSheet(get_or_add_sheet(doc, sheet_name))
            ctrl.freezeAtPosition(0, 2)
        ctrl.setActiveSheet(get_or_add_sheet(doc, "view_dashboards"))
    except Exception as e:
        print("freeze skipped:", e)

    try:
        set_open_event(doc)
        open_event = "on"
    except Exception as e:
        open_event = "OFF (%s)" % type(e).__name__
        print("OnLoad wiring skipped:", e)
    doc.store()
    print("OK sheets=%d forms=%d meta_rows=%d open_event=%s"
          % (len(groups), len(spec), meta_row - 1, open_event))


if __name__ == "__main__":
    try:
        build_app()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
