"""
Spec-driven form generator for the Tkinter app.

Reads exports/forms_spec.json (the SAME single source of truth used by the Excel
and LibreOffice/ODS front-ends) and builds input forms + list views, so all three
front-ends stay in lockstep. See NORMALIZATION_ERPNEXT_PLAN.md §6.

Widget construction is separated from spec logic so the spec/coercion layer can be
unit-tested headlessly (no display required).
"""
import json
from pathlib import Path

# spec field type -> components.FormField widget type
TYPE_TO_WIDGET = {
    "text": "text",
    "number": "text",
    "currency": "text",
    "date": "date",
    "bool": "dropdown",
    "select": "dropdown",
    "link": "dropdown",
    "longtext": "textarea",
}


def spec_path():
    return Path(__file__).resolve().parents[2] / "exports" / "forms_spec.json"


def load_forms_spec(path=None):
    p = Path(path) if path else spec_path()
    return json.load(open(p, encoding="utf-8"))


def form_names(spec=None):
    spec = spec or load_forms_spec()
    return list(spec["forms"].keys())


def field_descriptors(form_name, lang="en", spec=None):
    """Return a UI-agnostic list of field descriptors for a form.

    Each descriptor: {name, label, widget, required, options}
    `options` is filled for select fields; link fields are marked for the caller
    to populate from the repository.
    """
    spec = spec or load_forms_spec()
    form = spec["forms"][form_name]
    out = []
    for f in form["fields"]:
        widget = TYPE_TO_WIDGET.get(f.get("type", "text"), "text")
        options = None
        if f.get("type") == "select":
            options = list(f.get("options", []))
        elif f.get("type") == "bool":
            options = ["", "True", "False"]
        out.append({
            "name": f["name"],
            "label": f.get(f"label_{lang}") or f.get("label_en") or f["name"],
            "widget": widget,
            "type": f.get("type", "text"),
            "required": bool(f.get("required")),
            "link_target": f.get("target") if f.get("type") == "link" else None,
            "options": options,
        })
    return out


def coerce(field_type, raw):
    """Coerce a raw string value to the canonical python type for storage."""
    if raw is None or raw == "":
        return None
    if field_type in ("number",):
        return int(float(raw))
    if field_type in ("currency",):
        return float(raw)
    if field_type == "link":
        try:
            return int(raw)
        except (ValueError, TypeError):
            return raw          # may be a name until resolved
    if field_type == "bool":
        return str(raw).strip().lower() in ("1", "true", "yes", "y")
    return str(raw).strip()


# ---------------------------------------------------------------------------
# Tkinter binding (only used when a display is available)
# ---------------------------------------------------------------------------
def build_form(parent, form_name, lang="en", link_options=None, spec=None):
    """Build FormField widgets for a form. `link_options` is a dict
    {table: [(id, label), ...]} used to populate link/select dropdowns.
    Returns (title, {field_name: (FormField, descriptor)})."""
    from ui.components import FormField      # imported lazily (needs tkinter runtime)
    spec = spec or load_forms_spec()
    title = spec["forms"][form_name].get(f"title_{lang}") or form_name
    link_options = link_options or {}
    fields = {}
    for d in field_descriptors(form_name, lang, spec):
        ff = FormField(parent, d["label"], field_type=d["widget"], required=d["required"])
        if d["widget"] == "dropdown":
            if d["options"]:
                ff.field["values"] = d["options"]
            elif d["link_target"] and d["link_target"] in link_options:
                pairs = link_options[d["link_target"]]
                ff.field["values"] = [f"{i} — {lbl}" for i, lbl in pairs]
        fields[d["name"]] = (ff, d)
    return title, fields


def collect_record(fields):
    """Read a built form's widgets into a canonical {column: value} dict.
    Link dropdown values formatted 'id — label' are parsed back to the id."""
    record = {}
    for name, (ff, d) in fields.items():
        raw = ff.get_value()
        if d["type"] == "link" and isinstance(raw, str) and "—" in raw:
            raw = raw.split("—", 1)[0].strip()
        record[name] = coerce(d["type"], raw)
    return record
