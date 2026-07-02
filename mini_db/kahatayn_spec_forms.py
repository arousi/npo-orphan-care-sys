# -*- coding: utf-8 -*-
"""
Spec-driven LibreOffice (APSO/Python) macros for the NPO Orphan Care System.

Reads exports/forms_spec.json — the SAME single source of truth used by the Excel
and Tkinter front-ends — and provides generic Add/View macros wired to buttons on
the `input_dashboards` sheet. See NORMALIZATION_ERPNEXT_PLAN.md §6.

Deploy (on the user's machine, not runnable in a sandbox):
  1. Install the APSO extension for LibreOffice.
  2. Copy this file to the LibreOffice user Scripts/python directory, e.g.:
       Windows: %APPDATA%\\LibreOffice\\4\\user\\Scripts\\python\\
       Linux:   ~/.config/libreoffice/4/user/Scripts/python/
  3. Open main.ods. Assign the buttons on `input_dashboards` to the form_* macros
     below (Tools > Macros, or right-click a Form Control > Assign Macro).

The macros use only the UNO API + the standard library, so they run wherever
LibreOffice's Python bridge runs. `XSCRIPTCONTEXT` is injected by LibreOffice.
"""
import os
import json

# ---------------------------------------------------------------------------
# spec + document helpers
# ---------------------------------------------------------------------------
def _doc():
    return XSCRIPTCONTEXT.getDocument()  # noqa: F821 (LibreOffice global)


def _doc_dir():
    """Filesystem directory of the current document (to locate exports/)."""
    from com.sun.star.uno import RuntimeException  # noqa
    url = _doc().getURL()
    if url.startswith("file://"):
        from urllib.parse import unquote
        path = unquote(url[7:])
        if os.name == "nt" and path.startswith("/"):
            path = path[1:]
        return os.path.dirname(path)
    return os.getcwd()


def _load_spec():
    path = os.path.join(_doc_dir(), "exports", "forms_spec.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------------------
# UI helpers (UNO)
# ---------------------------------------------------------------------------
def _toolkit_ctx():
    ctx = XSCRIPTCONTEXT.getComponentContext()  # noqa: F821
    smgr = ctx.getServiceManager()
    tk = smgr.createInstanceWithContext("com.sun.star.awt.Toolkit", ctx)
    return ctx, smgr, tk


def _msg(text, title="Kahatayn"):
    from com.sun.star.awt.MessageBoxType import MESSAGEBOX
    from com.sun.star.awt.MessageBoxButtons import BUTTONS_OK
    _, _, tk = _toolkit_ctx()
    box = tk.createMessageBox(None, MESSAGEBOX, BUTTONS_OK, title, str(text))
    box.execute()


def _input(prompt, title="Kahatayn", default=""):
    """Minimal single-line input dialog. Returns text or None if cancelled."""
    ctx, smgr, _ = _toolkit_ctx()
    dlg_model = smgr.createInstanceWithContext(
        "com.sun.star.awt.UnoControlDialogModel", ctx)
    dlg_model.Width, dlg_model.Height, dlg_model.Title = 200, 70, title

    lbl = dlg_model.createInstance("com.sun.star.awt.UnoControlFixedTextModel")
    lbl.PositionX, lbl.PositionY, lbl.Width, lbl.Height = 6, 6, 188, 20
    lbl.Label = prompt
    dlg_model.insertByName("lbl", lbl)

    edit = dlg_model.createInstance("com.sun.star.awt.UnoControlEditModel")
    edit.PositionX, edit.PositionY, edit.Width, edit.Height = 6, 28, 188, 14
    edit.Text = default
    dlg_model.insertByName("edit", edit)

    ok = dlg_model.createInstance("com.sun.star.awt.UnoControlButtonModel")
    ok.PositionX, ok.PositionY, ok.Width, ok.Height = 96, 48, 45, 16
    ok.Label, ok.PushButtonType = "OK", 1        # 1 = OK
    dlg_model.insertByName("ok", ok)

    cancel = dlg_model.createInstance("com.sun.star.awt.UnoControlButtonModel")
    cancel.PositionX, cancel.PositionY, cancel.Width, cancel.Height = 148, 48, 45, 16
    cancel.Label, cancel.PushButtonType = "Cancel", 2   # 2 = Cancel
    dlg_model.insertByName("cancel", cancel)

    dlg = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialog", ctx)
    dlg.setModel(dlg_model)
    _, _, tk = _toolkit_ctx()
    dlg.createPeer(tk, None)
    ok_pressed = dlg.execute()          # 1 if OK, 0 if cancel
    value = dlg.getControl("edit").getModel().Text
    dlg.dispose()
    return value if ok_pressed == 1 else None


# ---------------------------------------------------------------------------
# sheet I/O
# ---------------------------------------------------------------------------
def _sheet(name):
    sheets = _doc().getSheets()
    return sheets.getByName(name) if sheets.hasByName(name) else None


def _headers(sheet):
    cur = sheet.createCursor()
    cur.gotoEndOfUsedArea(False)
    ncols = cur.getRangeAddress().EndColumn + 1
    return [sheet.getCellByPosition(c, 0).getString() for c in range(max(ncols, 1))]


def _first_empty_row(sheet):
    cur = sheet.createCursor()
    cur.gotoEndOfUsedArea(False)
    return cur.getRangeAddress().EndRow + 1     # row after last used (0-based)


def _lookup_options(target):
    """Return [(id, name)] from a target sheet (id col 0, name col 1)."""
    sheet = _sheet(target)
    if sheet is None:
        return []
    out = []
    last = _first_empty_row(sheet)
    for r in range(1, last):
        _id = sheet.getCellByPosition(0, r).getString()
        name = sheet.getCellByPosition(1, r).getString()
        if _id:
            out.append((_id, name))
    return out


def _append_record(sheet_name, record):
    sheet = _sheet(sheet_name)
    if sheet is None:
        _msg("Sheet not found: %s" % sheet_name)
        return False
    headers = _headers(sheet)
    row = _first_empty_row(sheet)
    # auto id
    if "id" in headers and not record.get("id"):
        record["id"] = row  # simple sequential id (row index); replace with max+1 if needed
    for col, val in record.items():
        if col in headers and val not in (None, ""):
            c = headers.index(col)
            cell = sheet.getCellByPosition(c, row)
            try:
                cell.setValue(float(val))
            except (ValueError, TypeError):
                cell.setString(str(val))
    return True


# ---------------------------------------------------------------------------
# generic add / view
# ---------------------------------------------------------------------------
def _coerce_prompt(field, lang="ar"):
    label = field.get("label_%s" % lang) or field.get("label_en") or field["name"]
    req = " *" if field.get("required") else ""
    ftype = field.get("type", "text")
    if ftype == "select" and field.get("options"):
        label += "  [%s]" % " / ".join(field["options"])
    return label + req, ftype


def add_record(form_name, lang="ar"):
    spec = _load_spec()
    form = spec["forms"].get(form_name)
    if not form:
        _msg("Unknown form: %s" % form_name)
        return
    record = {}
    for field in form["fields"]:
        prompt, ftype = _coerce_prompt(field, lang)
        if ftype == "link":
            opts = _lookup_options(field.get("target"))
            hint = "; ".join("%s=%s" % (i, n) for i, n in opts[:15])
            prompt += ("  [%s]" % hint if hint else "")
        value = _input(prompt, title=form.get("title_%s" % lang, form_name))
        if value is None:                       # cancelled
            _msg("Cancelled.")
            return
        if field.get("required") and not value.strip():
            _msg("Required: %s" % field["name"])
            return
        record[field["name"]] = value.strip()
    if _append_record(form["table"], record):
        _msg("Saved to %s ✓" % form["table"])


# ---------------------------------------------------------------------------
# button entry points (assign these to buttons on input_dashboards)
# ---------------------------------------------------------------------------
def form_person(*a):        add_record("person")
def form_contact(*a):       add_record("contact")
def form_bank_account(*a):  add_record("bank_account")
def form_family(*a):        add_record("family")
def form_representative(*a):add_record("representative")
def form_orphan(*a):        add_record("orphan")
def form_donor(*a):         add_record("donor")
def form_volunteer(*a):     add_record("volunteer")
def form_donation(*a):      add_record("donation")
def form_sponsorship(*a):   add_record("sponsorship")
def form_disbursement(*a):  add_record("disbursement")
def form_assessment(*a):    add_record("assessment")
def form_document(*a):      add_record("document")


g_exportedScripts = (
    form_person, form_contact, form_bank_account, form_family, form_representative,
    form_orphan, form_donor, form_volunteer, form_donation, form_sponsorship,
    form_disbursement, form_assessment, form_document,
)
