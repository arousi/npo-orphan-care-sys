# -*- coding: utf-8 -*-
"""
Dashboard builder macro for the NPO Orphan Care System (LibreOffice / APSO).

`build_dashboard()` (re)builds the `input_dashboards` sheet of the open workbook
into a bilingual launcher: a title, instructions, grouped section headers, and one
push-button per form — each wired to the matching `form_*` macro in
`kahatayn_spec_forms.py`. It is idempotent: existing controls are cleared first,
so you can re-run it after adding forms.

Deploy (on your machine — not runnable in a sandbox):
  1. Install APSO; copy this file AND kahatayn_spec_forms.py to the LibreOffice
     user scripts dir (Windows: %APPDATA%\\LibreOffice\\4\\user\\Scripts\\python\\).
  2. Open main.ods, then run: Tools > Macros > Organize Python Macros (APSO) >
     kahatayn_dashboard > build_dashboard.
  3. The buttons appear on `input_dashboards`; click any to open its entry form.

`XSCRIPTCONTEXT` is injected by LibreOffice at runtime.
"""
import os
import json
import uno
from com.sun.star.script import ScriptEventDescriptor

# form key -> (english label, arabic label); order defines layout within a group
GROUPS = [
    ("People & Contacts | الأشخاص والاتصال", [
        ("person",        "Register Person",   "تسجيل شخص"),
        ("contact",       "Contact Info",      "بيانات الاتصال"),
        ("bank_account",  "Bank Account",      "حساب مصرفي"),
        ("donor",         "Register Donor",    "تسجيل متبرع"),
        ("volunteer",     "Register Volunteer","تسجيل متطوع"),
    ]),
    ("Family & Care | الأسرة والرعاية", [
        ("family",         "Register Family",     "تسجيل أسرة"),
        ("representative", "Family Rep.",         "ممثل الأسرة"),
        ("orphan",         "Register Orphan",     "تسجيل يتيم"),
        ("sponsorship",    "Add Sponsorship",     "إضافة كفالة"),
        ("assessment",     "Add Assessment",      "إضافة تقييم"),
    ]),
    ("Money | المالية", [
        ("donation",     "Add Donation",     "إضافة تبرع"),
        ("disbursement", "Add Disbursement", "إضافة صرف"),
    ]),
    ("Documents | المستندات", [
        ("document", "Add Document", "إضافة مستند"),
    ]),
]

MACRO_URI = "vnd.sun.star.script:kahatayn_spec_forms.py${key}?language=Python&location=user"

# layout constants (1/100 mm)
X0, Y0 = 500, 2600
BTN_W, BTN_H = 4600, 900
GAP_X, GAP_Y = 400, 500
COLS = 4
ROW_H = BTN_H + GAP_Y
GROUP_GAP = 1100


def _doc():
    return XSCRIPTCONTEXT.getDocument()  # noqa: F821


def _sheet(name):
    sheets = _doc().getSheets()
    if not sheets.hasByName(name):
        sheets.insertNewByName(name, sheets.getCount())
    return sheets.getByName(name)


def _clear_controls(sheet):
    draw_page = sheet.DrawPage
    while draw_page.Count > 0:
        draw_page.remove(draw_page.getByIndex(0))
    forms = draw_page.Forms
    while forms.Count > 0:
        forms.removeByIndex(0)


def _get_form(sheet):
    forms = sheet.DrawPage.Forms
    if forms.Count == 0:
        form = _doc().createInstance("com.sun.star.form.component.Form")
        form.Name = "Standard"
        forms.insertByIndex(0, form)
    return forms.getByIndex(0)


def _add_button(sheet, form, name, label, x, y):
    doc = _doc()
    model = doc.createInstance("com.sun.star.form.component.CommandButton")
    model.Name = name
    model.Label = label
    model.HelpText = label
    shape = doc.createInstance("com.sun.star.drawing.ControlShape")
    shape.setSize(uno.createUnoStruct("com.sun.star.awt.Size", BTN_W, BTN_H))
    shape.setPosition(uno.createUnoStruct("com.sun.star.awt.Point", x, y))
    shape.setControl(model)
    sheet.DrawPage.add(shape)      # auto-registers the model into the form
    return model


def _wire_events(form, mapping):
    """Register each button's actionPerformed -> its form_* macro."""
    for i in range(form.Count):
        model = form.getByIndex(i)
        key = mapping.get(model.Name)
        if not key:
            continue
        ev = ScriptEventDescriptor()
        ev.ListenerType = "XActionListener"
        ev.EventMethod = "actionPerformed"
        ev.ScriptType = "Script"
        ev.ScriptCode = MACRO_URI.format(key="form_" + key)
        form.registerScriptEvent(i, ev)


def _title(sheet):
    sheet.getCellByPosition(0, 0).setString(
        "Kahatayn — Data Entry  |  كهاتين — إدخال البيانات")
    sheet.getCellByPosition(0, 1).setString(
        "Click a button to open its form.  |  اضغط زراً لفتح النموذج.")


def build_dashboard(*args):
    sheet = _sheet("input_dashboards")
    _clear_controls(sheet)
    _title(sheet)
    form = _get_form(sheet)

    mapping = {}          # control name -> form key
    y = Y0
    row_for_cell = 3      # spreadsheet row for group header text
    for group_title, forms in GROUPS:
        # group header (as a cell, above the button strip)
        # place header text roughly aligned with the button band
        sheet.getCellByPosition(0, row_for_cell).setString(group_title)
        y_header = y
        y += 900
        for idx, (key, en, ar) in enumerate(forms):
            col = idx % COLS
            row = idx // COLS
            x = X0 + col * (BTN_W + GAP_X)
            by = y + row * ROW_H
            name = "btn_" + key
            _add_button(sheet, form, name, "%s\n%s" % (en, ar), x, by)
            mapping[name] = key
        rows_used = (len(forms) + COLS - 1) // COLS
        y += rows_used * ROW_H + GROUP_GAP
        row_for_cell += rows_used * 4 + 3

    _wire_events(form, mapping)

    try:
        sheet.getColumns().getByIndex(0).Width = 6000
    except Exception:
        pass


g_exportedScripts = (build_dashboard,)
