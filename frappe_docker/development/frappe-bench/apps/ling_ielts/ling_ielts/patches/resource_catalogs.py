"""Initial editable catalogs, seeded once by the standard post-model-sync patch."""
import frappe


def execute():
    records = {
        "Learning Resource Type": [("Learning Material", "Learning Material"), ("Assessment Resource", "Assessment Resource")],
        "Learning Material Type": [(name, None) for name in ("Lesson", "Practice", "Reference")],
        "Assessment Type": [(name, None) for name in ("Placement Test", "Mock Test", "Practice Test")],
        "Learning Skill": [(name, None) for name in ("Listening", "Speaking", "Reading", "Writing")],
    }
    for doctype, values in records.items():
        for name, kind in values:
            if frappe.db.exists(doctype, name):
                continue
            doc = frappe.new_doc(doctype)
            doc.type_name = name
            doc.enabled = 1
            if kind:
                doc.resource_kind = kind
            doc.insert()
