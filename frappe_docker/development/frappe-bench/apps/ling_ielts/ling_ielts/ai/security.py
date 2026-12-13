import frappe
from frappe.model import get_permitted_fields


def actor():
    user = frappe.session.user
    if not user or user == "Guest" or not frappe.db.get_value("User", user, "enabled"):
        frappe.throw("Please sign in with an active account.", frappe.AuthenticationError)
    return user


def fresh_permissions():
    user = actor()
    # Frappe caches roles and User Permissions; invalidate through its native API.
    frappe.clear_cache(user=user)
    frappe.set_user(user)


def check_student(student):
    user = actor()
    doc = frappe.get_doc("Student", student)
    doc.check_permission("read")
    roles = set(frappe.get_roles(user))
    if user == "Administrator" or roles.intersection({"System Manager", "Education Manager"}):
        return doc
    if doc.user == user:
        return doc
    from ling_ielts.relationships import is_guardian_user
    if is_guardian_user(student, user):
        return doc
    if "Instructor" in roles:
        from ling_ielts.ling_leave import is_assigned_instructor_user
        for group in frappe.get_list("Student Group", fields=["name"], limit=1000):
            parent = frappe.get_doc("Student Group", group.name)
            parent.check_permission("read")
            if any(row.student == student and row.active for row in parent.students):
                if is_assigned_instructor_user(frappe._dict(student_group=parent.name), user):
                    return doc
        frappe.throw("Student access denied.", frappe.PermissionError)
    if roles.intersection({"Student", "Guardian"}):
        frappe.throw("Student access denied.", frappe.PermissionError)
    # Staff without learner roles are still restricted by native document permissions.
    if "Academics User" not in roles and "Accounts User" not in roles and "Accounts Manager" not in roles:
        frappe.throw("Student access denied.", frappe.PermissionError)
    return doc


def check_record(doctype, name):
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    if doctype == "Student":
        return check_student(name)
    if doc.get("student"):
        check_student(doc.student)
    if doctype == "Student Group":
        roles = set(frappe.get_roles())
        if frappe.session.user != "Administrator" and not roles.intersection({"Education Manager", "System Manager"}):
            from education.education.api import is_guardian_of
            from ling_ielts.ling_leave import is_assigned_instructor_user
            if "Instructor" in roles:
                if not is_assigned_instructor_user(frappe._dict(student_group=name), frappe.session.user):
                    frappe.throw("Class access denied.", frappe.PermissionError)
            elif roles.intersection({"Student", "Guardian"}):
                if not any(row.active and (frappe.db.get_value("Student", row.student, "user") == frappe.session.user or is_guardian_of(row.student)) for row in doc.students):
                    frappe.throw("Class access denied.", frappe.PermissionError)
    if doctype == "Course Schedule":
        check_record("Student Group", doc.student_group)
    if doctype == "Instructor Reschedule Request":
        check_record("Course Schedule", doc.course_schedule)
    if doctype == "Instructor":
        roles = set(frappe.get_roles())
        if "Instructor" in roles and not roles.intersection({"Education Manager", "System Manager"}):
            employee_user = frappe.db.get_value("Employee", doc.employee, "user_id") if doc.employee and frappe.db.table_exists("Employee") else None
            if doc.custom_email != frappe.session.user and employee_user != frappe.session.user:
                frappe.throw("Instructor access denied.", frappe.PermissionError)
    return doc


def scope_valid(refs):
    try:
        actor()
        for ref in refs:
            if ref.get("aggregate"):
                from ling_ielts.ai.class_stats import require_fields, require_staff
                if ref["aggregate"] == "finance":
                    from ling_ielts.ai.aggregates import FINANCE_FIELDS
                    require_staff(("manager",))
                    require_fields("Fees", FINANCE_FIELDS)
                    continue
                if ref["aggregate"] == "learning":
                    require_staff(("manager",))
                if ref["aggregate"] in ("grades", "learning"):
                    require_fields("Assessment Result", ["student_group", "student", "total_score", "maximum_score", "assessment_plan"])
                    require_fields("Assessment Plan", ["schedule_date", "student_group"])
                if ref["aggregate"] in ("attendance", "learning"):
                    require_fields("Student Attendance", ["student_group", "student", "status", "date"])
                if ref["aggregate"] == "center_count":
                    require_staff(("manager",))
                    require_fields("Student", ["enabled"])
                    continue
                require_staff()
                require_fields("Student", ["enabled"])
            doc = check_record(ref["doctype"], ref["name"])
            permitted = set(get_permitted_fields(doc.doctype, user=frappe.session.user))
            if not set(ref.get("fields", [])).issubset(permitted):
                return False
        return True
    except (frappe.PermissionError, frappe.DoesNotExistError, frappe.AuthenticationError):
        return False


def own_session(name, lock=False):
    actor()
    if lock:
        frappe.db.sql("SELECT name FROM `tabLing AI Chat Session` WHERE name=%s FOR UPDATE", name)
    doc = frappe.get_doc("Ling AI Chat Session", name)
    if doc.user != frappe.session.user:
        frappe.throw("Conversation access denied.", frappe.PermissionError)
    doc.check_permission("read")
    return doc


def has_permission(doc, user=None, permission_type=None, **kwargs):
    user = user or frappe.session.user
    if not user or user == "Guest":
        return False
    if doc.doctype == "Ling AI Chat Session":
        return doc.user == user
    if doc.doctype == "Ling AI Chat Message":
        return frappe.db.get_value("Ling AI Chat Session", doc.session, "user") == user
    return doc.requested_by == user and scope_valid(frappe.parse_json(doc.sources or "[]"))


def query_conditions(user=None):
    user = user or frappe.session.user
    return "`tabLing AI Chat Session`.`user`=" + frappe.db.escape(user)


def message_query_conditions(user=None):
    user = user or frappe.session.user
    return "`tabLing AI Chat Message`.`session` IN (SELECT name FROM `tabLing AI Chat Session` WHERE `user`=" + frappe.db.escape(user) + ")"


def report_query_conditions(user=None):
    return "`tabLing AI Progress Report`.`requested_by`=" + frappe.db.escape(user or frappe.session.user)
