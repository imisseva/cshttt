"""Idempotent native Custom DocPerm configuration; no changes to core source files."""
import json
from pathlib import Path

import frappe
from frappe.permissions import setup_custom_perms

from ling_ielts.role_access import CATALOG, SCOPED

RIGHTS = ("read", "select", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import", "share", "print", "email")
TEACHER_EDIT = {"Instructor Availability", "IELTS Placement Test", "Level Transfer Request", "Instructor Reschedule Request",
                "Student Attendance", "Student Attendance Tool", "Assessment Plan", "Assessment Result"}
TEACHER_READ = {"Student", "Student Group", "Course Schedule", "Instructor", "Program Enrollment"} | CATALOG
LEARNER_READ = {"Student", "Student Group", "Course Schedule", "Program Enrollment", "Student Attendance", "Assessment Result",
                "Assessment Plan", "Level Transfer Request", "Student Leave Application", "Fees", "Program", "Course"}
MANAGED_TYPES = SCOPED | CATALOG | {"User", "Role Profile", "Student Leave Application", "Student Attendance Tool", "Fee Structure"}


def grants(doctype, role):
    rights = set()
    if role in {"Education Manager", "System Manager"}:
        rights = {"read", "select", "write", "create", "delete", "report", "export", "print", "email"}
        if frappe.get_meta(doctype).is_submittable:
            rights |= {"submit", "cancel", "amend"}
        if doctype == "Level Transfer Request":
            rights.discard("cancel")
        if doctype == "Student Leave Application":
            rights = {"read", "select", "report", "print"}  # existing BR: responsible teacher approves
        if doctype == "User":
            rights.discard("delete")
        if doctype == "Role Profile" and role == "Education Manager":
            rights = {"read", "select", "print"}
    elif role == "Instructor":
        if doctype in TEACHER_READ | TEACHER_EDIT:
            rights = {"read", "select", "print"}
        if doctype in TEACHER_EDIT:
            rights |= {"write", "create"}
        if doctype in {"Student Attendance", "Assessment Plan", "Assessment Result"}:
            rights.add("submit")
        if doctype == "Student Leave Application":
            rights = {"read", "select", "write", "create", "submit", "cancel", "print"}
        if doctype == "User":
            rights = {"read", "select", "write"}  # record hook restricts to self
    elif role in {"Student", "Guardian"}:
        if doctype in LEARNER_READ or (role == "Guardian" and doctype == "Guardian"):
            rights = {"read", "select", "print"}
        if role == "Student" and doctype == "Level Transfer Request":
            rights.add("write")
        if role in {"Student", "Guardian"} and doctype == "Student Leave Application":
            rights.add("create")
        if doctype == "User":
            rights = {"read", "select", "write"}
    return rights


def apply_role_permissions():
    backup = Path(frappe.get_site_path("private", "code_backups", "ling_role_permissions_before_v1.json"))
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        snapshot = {"custom_permissions": frappe.get_all("Custom DocPerm", filters={"parent": ["in", sorted(MANAGED_TYPES)]}, fields=["*"]),
                    "profiles": {name: [r.role for r in frappe.get_doc("Role Profile", name).roles]
                        for name in frappe.get_all("Role Profile", filters={"name": ["like", "Ling IELTS - %"]}, pluck="name")},
                    "user_roles": {user: frappe.get_roles(user) for user in frappe.get_all("Has Role", filters={"role": "Instructor", "parenttype": "User"}, pluck="parent")}}
        backup.write_text(json.dumps(snapshot, default=str, ensure_ascii=False, indent=2), encoding="utf-8")
    for doctype in sorted(MANAGED_TYPES):
        if not frappe.db.exists("DocType", doctype):
            continue
        setup_custom_perms(doctype)  # copy all native rules before modifying managed roles
        for role in ("Education Manager", "System Manager", "Instructor", "Student", "Guardian"):
            if not frappe.db.exists("Role", role):
                continue
            rows = frappe.get_all("Custom DocPerm", filters={"parent": doctype, "role": role, "permlevel": 0}, pluck="name")
            values = {right: int(right in grants(doctype, role)) for right in RIGHTS}
            if not rows:
                frappe.get_doc({"doctype": "Custom DocPerm", "parent": doctype, "parenttype": "DocType",
                                "parentfield": "permissions", "role": role, "permlevel": 0, **values}).insert(ignore_permissions=True)
            else:
                for row in rows:
                    frappe.db.set_value("Custom DocPerm", row, values, update_modified=False)
        # Academic staff must not inherit account-administration privileges.
        if doctype == "User":
            for row in frappe.get_all("Custom DocPerm", filters={"parent": "User", "role": "Academics User"}, pluck="name"):
                frappe.db.set_value("Custom DocPerm", row, {right: 0 for right in RIGHTS}, update_modified=False)
        frappe.clear_cache(doctype=doctype)
    # Keep reference links usable without exposing company administration to teachers.
    setup_custom_perms("Company")
    if not frappe.db.exists("Custom DocPerm", {"parent": "Company", "role": "Instructor", "permlevel": 0}):
        frappe.get_doc({"doctype": "Custom DocPerm", "parent": "Company", "parenttype": "DocType", "parentfield": "permissions",
                        "role": "Instructor", "permlevel": 0, "select": 1}).insert(ignore_permissions=True)
    frappe.clear_cache(doctype="Company")
    # Learners may see their class profile, but never the class's entire student roster.
    # Native field-level permissions redact this child table in Desk and REST responses.
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    snapshot = json.loads(backup.read_text(encoding="utf-8"))
    if "group_roster_property" not in snapshot:
        snapshot["group_roster_property"] = frappe.get_all("Property Setter", filters={"doc_type": "Student Group", "field_name": "students", "property": "permlevel"}, fields=["*"])
        backup.write_text(json.dumps(snapshot, default=str, ensure_ascii=False, indent=2), encoding="utf-8")
    make_property_setter("Student Group", "students", "permlevel", 1, "Int")
    for role in ("System Manager", "Education Manager", "Academics User", "Instructor"):
        filters = {"parent": "Student Group", "role": role, "permlevel": 1}
        values = {right: int(right in {"read", "select"} or (right == "write" and role != "Instructor")) for right in RIGHTS}
        existing = frappe.db.get_value("Custom DocPerm", filters, "name")
        if existing:
            frappe.db.set_value("Custom DocPerm", existing, values, update_modified=False)
        else:
            frappe.get_doc({"doctype": "Custom DocPerm", "parenttype": "DocType", "parentfield": "permissions", **filters, **values}).insert(ignore_permissions=True)
    frappe.clear_cache(doctype="Student Group")
    # Delegate only app Role Profile selection, keeping raw roles/API secrets at level 1.
    snapshot = json.loads(backup.read_text(encoding="utf-8"))
    if "user_profile_properties" not in snapshot:
        snapshot["user_profile_properties"] = frappe.get_all("Property Setter", filters={"doc_type": "User", "field_name": ["in", ["role_profiles", "role_profile_name"]], "property": "permlevel"}, fields=["*"])
        backup.write_text(json.dumps(snapshot, default=str, ensure_ascii=False, indent=2), encoding="utf-8")
    for field in ("role_profiles", "role_profile_name"):
        make_property_setter("User", field, "permlevel", 2, "Int")
    for role in ("System Manager", "Education Manager"):
        filters = {"parent": "User", "role": role, "permlevel": 2}
        values = {right: int(right in {"read", "write"}) for right in RIGHTS}
        existing = frappe.db.get_value("Custom DocPerm", filters, "name")
        if existing:
            frappe.db.set_value("Custom DocPerm", existing, values, update_modified=False)
        else:
            frappe.get_doc({"doctype": "Custom DocPerm", "parenttype": "DocType", "parentfield": "permissions", **filters, **values}).insert(ignore_permissions=True)
    frappe.clear_cache(doctype="User")


def narrow_teacher_roles():
    for user in set(frappe.get_all("Has Role", filters={"role": "Instructor", "parenttype": "User"}, pluck="parent")):
        roles = set(frappe.get_roles(user))
        if user == "Administrator" or roles & {"Education Manager", "System Manager"}:
            continue
        remove = roles & {"Academics User", "Accounts User", "Accounts Manager"}
        if remove:
            doc = frappe.get_doc("User", user)
            doc.set("roles", [{"role": row.role} for row in doc.roles if row.role not in remove])
            # A broad profile would otherwise silently re-add the removed roles in User.validate.
            if any(set(row.role for row in frappe.get_doc("Role Profile", profile.role_profile).roles) & remove
                   for profile in doc.role_profiles):
                doc.set("role_profiles", [{"role_profile": "Ling IELTS - Giáo viên"}])
                doc.role_profile_name = None
            doc.save(ignore_permissions=True)
        frappe.clear_cache(user=user)
