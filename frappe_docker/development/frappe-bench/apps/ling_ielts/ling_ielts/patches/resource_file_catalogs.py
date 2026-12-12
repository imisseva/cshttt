"""Approved attachment defaults and extensible file roles, once after schema sync."""
import frappe


def execute():
    settings = frappe.get_single("Learning Resource Settings")
    for field in settings.meta.fields:
        if field.default is not None and not settings.get(field.fieldname):
            settings.set(field.fieldname, field.default)
    settings.save()
    for name in ("Main Material", "Supporting Material", "Audio", "Transcript", "Answer Key", "Scoring Rubric", "Explanation", "Other"):
        if not frappe.db.exists("Learning Resource File Role", name):
            frappe.get_doc({"doctype": "Learning Resource File Role", "type_name": name,
                "enabled": 1, "is_main_material": int(name == "Main Material"),
                "is_answer_key": int(name == "Answer Key")}).insert()
