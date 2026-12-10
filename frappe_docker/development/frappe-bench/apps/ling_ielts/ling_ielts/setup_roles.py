"""Thiết lập Role Profile và quyền quản lý người dùng cho Ling IELTS."""
import frappe

LING_ROLE_PROFILES = {
    "Ling IELTS - Quản lý": [
        "Education Manager",
        "Academics User",
        "Accounts Manager",
        "Accounts User",
    ],
    "Ling IELTS - Giáo viên": [
        "Instructor",
    ],
    "Ling IELTS - Học viên": [
        "Student",
    ],
    "Ling IELTS - Phụ huynh": [
        "Guardian",
    ],
}

MANAGER_DOC_PERMS = [
    ("User", {"read": 1, "write": 1, "create": 1}),
    ("Role Profile", {"read": 1}),
    ("Role", {"read": 1}),
    ("User Permission", {"read": 1, "write": 1, "create": 1, "delete": 1}),
]


def ensure_ling_roles_and_profiles():
    """Tạo sẵn 4 Role Profile của Ling IELTS và cấp quyền quản lý User cho Education Manager."""
    from ling_ielts.role_setup import apply_role_permissions, narrow_teacher_roles
    apply_role_permissions()
    for profile_name, role_names in LING_ROLE_PROFILES.items():
        valid_roles = [r for r in role_names if frappe.db.exists("Role", r)]
        if not frappe.db.exists("Role Profile", profile_name):
            doc = frappe.get_doc(
                {
                    "doctype": "Role Profile",
                    "role_profile": profile_name,
                    "roles": [{"role": r} for r in valid_roles],
                }
            )
            doc.insert(ignore_permissions=True)
        else:
            doc = frappe.get_doc("Role Profile", profile_name)
            if {row.role for row in doc.roles} != set(valid_roles):
                doc.set("roles", [{"role": role} for role in valid_roles])
                doc.save(ignore_permissions=True)

    for dt, perms in MANAGER_DOC_PERMS:
        if not frappe.db.exists("Role", "Education Manager") or not frappe.db.exists("DocType", dt):
            continue
        existing = frappe.db.exists(
            "Custom DocPerm",
            {"parent": dt, "role": "Education Manager", "permlevel": 0},
        )
        if not existing:
            perm_doc = frappe.get_doc(
                {
                    "doctype": "Custom DocPerm",
                    "parent": dt,
                    "parenttype": "DocType",
                    "parentfield": "permissions",
                    "role": "Education Manager",
                    "permlevel": 0,
                    **perms,
                }
            )
            perm_doc.insert(ignore_permissions=True)

    narrow_teacher_roles()

    for portal_role in ("Student", "Guardian"):
        if frappe.db.exists("Role", portal_role):
            frappe.db.set_value("Role", portal_role, "home_page", "ling-portal")
