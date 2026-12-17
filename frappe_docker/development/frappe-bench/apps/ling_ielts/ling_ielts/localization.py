"""Native Vietnamese UI defaults; identifiers and business values stay unchanged."""
import json
from pathlib import Path

import frappe


def enable_vietnamese_once():
    """Migrate Ling accounts once, then respect each user's language preference."""
    marker = "ling_vietnamese_ui_v1"
    if frappe.db.get_default(marker):
        return
    if not frappe.db.exists("Language", "vi"):
        frappe.throw("Vietnamese (vi) must be installed before enabling the Ling interface.")

    ling_roles = {"Education Manager", "Instructor", "Student", "Guardian"}
    users = []
    for user in frappe.get_all("User", filters={"enabled": 1}, fields=["name", "language"]):
        if user.language not in (None, "", "en"):
            continue
        if user.name == "Administrator" or ling_roles.intersection(frappe.get_roles(user.name)):
            users.append(dict(user))

    # Keep the previous non-secret preferences private to this site, outside app/Git.
    backup = Path(frappe.get_site_path("private", "code_backups", "language_before_vi_v1.json"))
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        backup.write_text(json.dumps({"system_language": frappe.get_system_settings("language"),
                                      "users": users}, ensure_ascii=False, indent=2), encoding="utf-8")

    settings = frappe.get_single("System Settings")
    settings.language = "vi"
    settings.save(ignore_permissions=True)
    for user in users:
        frappe.db.set_value("User", user["name"], "language", "vi", update_modified=False)
        frappe.clear_cache(user=user["name"])
    frappe.db.set_default(marker, "1")
    from frappe.translate import clear_cache
    clear_cache()


LEGACY_CLIENT_SCRIPTS = (
    "Lọc phòng theo loại phòng",
    "Kiểm tra học phí Student Group",
)

DEFAULT_GRADING_SCALE = "Ling IELTS Default"


def ensure_default_grading_scale():
    """Return a submitted default Grading Scale so hidden Assessment fields still pass Education validation."""
    if frappe.db.exists("Grading Scale", {"name": DEFAULT_GRADING_SCALE, "docstatus": 1}):
        return DEFAULT_GRADING_SCALE
    if frappe.db.exists("Grading Scale", {"name": DEFAULT_GRADING_SCALE, "docstatus": 0}):
        doc = frappe.get_doc("Grading Scale", DEFAULT_GRADING_SCALE)
        doc.flags.ignore_permissions = True
        doc.submit()
        return doc.name
    if not frappe.db.exists("Grading Scale", DEFAULT_GRADING_SCALE):
        doc = frappe.get_doc({
            "doctype": "Grading Scale",
            "grading_scale_name": DEFAULT_GRADING_SCALE,
            "intervals": [{"grade_code": "-", "threshold": 0}],
        })
        doc.insert(ignore_permissions=True)
        doc.flags.ignore_permissions = True
        doc.submit()
        return doc.name
    return frappe.db.get_value("Grading Scale", {"docstatus": 1}, "name")


def ensure_assessment_grading_scale(doc, method=None):
    """Auto-fill hidden Grading Scale on Assessment Plan and Assessment Result."""
    if doc.get("grading_scale"):
        return
    plan_scale = (
        frappe.db.get_value("Assessment Plan", doc.assessment_plan, "grading_scale")
        if doc.doctype == "Assessment Result" and doc.get("assessment_plan")
        else None
    )
    scale = plan_scale or ensure_default_grading_scale()
    if scale:
        doc.grading_scale = scale


def ensure_ui_fixes():
    """Disable legacy DB Client Scripts superseded by ling_ielts JS and allow creating Fees."""
    changed = False
    ensure_default_grading_scale()
    from ling_ielts.ling_assessment import ensure_ielts_skill_criteria
    ensure_ielts_skill_criteria()
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    for doctype in ("Fees", "Assessment Plan"):
        for prop in ("in_create", "read_only"):
            make_property_setter(doctype, None, prop, 0, "Check", for_doctype=True)
        frappe.clear_cache(doctype=doctype)
    # Keep HR links/data available to integrations, while simplifying the teaching form.
    for field in ("employee", "department", "naming_series", "log_details", "instructor_log"):
        make_property_setter("Instructor", field, "hidden", 1, "Check")
    for field, label in {"instructor_name": "Tên giáo viên", "status": "Trạng thái",
                         "gender": "Giới tính", "custom_email": "Email tài khoản giáo viên",
                         "custom_instructor_type": "Loại giáo viên",
                         "custom_teaching_levels": "Cấp độ có thể giảng dạy"}.items():
        make_property_setter("Instructor", field, "label", label, "Data")
    frappe.clear_cache(doctype="Instructor")
    for name in LEGACY_CLIENT_SCRIPTS:
        if frappe.db.get_value("Client Script", name, "enabled"):
            frappe.db.set_value("Client Script", name, "enabled", 0, update_modified=False)
            changed = True

    fees_flags = frappe.db.get_value("DocType", "Fees", ["in_create", "read_only"], as_dict=True)
    if fees_flags and (fees_flags.in_create or fees_flags.read_only):
        frappe.db.set_value("DocType", "Fees", {"in_create": 0, "read_only": 0}, update_modified=False)
        frappe.clear_cache(doctype="Fees")
        changed = True

    if changed:
        frappe.clear_cache()
