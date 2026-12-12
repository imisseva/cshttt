"""Limit leave documents to their student/teachers; managers may view only."""
import frappe
from ling_ielts.relationships import is_guardian_user, guardian_sql
from frappe import _
from ling_ielts.ling_leave import is_assigned_instructor_user


def own_students(user):
    return frappe.get_all("Student", or_filters={"user": user, "student_email_id": user}, pluck="name")


def has_permission(doc, user=None, permission_type=None, ptype=None, **kwargs):
    user = user or frappe.session.user
    action = permission_type or ptype or "read"
    if user == "Administrator":
        return True
    if doc is None:
        return None
    roles = set(frappe.get_roles(user))
    if "Instructor" in roles and is_assigned_instructor_user(doc, user):
        return True
    if action in ("read", "select", "print", "report", "export") and roles.intersection({"System Manager", "Education Manager"}):
        return True
    if action == "create" and doc.is_new() and not doc.student and roles.intersection({"Student", "Guardian"}):
        return True  # The blank form is allowed; insertion validates the selected child.
    if "Guardian" in roles and action in ("read", "select", "print", "report", "create"):
        return is_guardian_user(doc.student, user)
    if action in ("read", "select", "create", "print") and doc.student in own_students(user):
        return True
    return False


def validate_access(doc, method=None):
    if doc.is_new() and not doc.student:
        frappe.throw(_("Hãy chọn học viên thuộc tài khoản của bạn."), frappe.PermissionError)
    if doc.is_new() and not is_assigned_instructor_user(doc, frappe.session.user):
        if doc.custom_leave_status not in (None, "", "Chờ duyệt") or doc.docstatus != 0:
            frappe.throw(_("Đơn mới phải chờ giáo viên phụ trách duyệt."), frappe.PermissionError)
    if not has_permission(doc, permission_type="create" if doc.is_new() else "write"):
        frappe.throw(_("Bạn chỉ được thao tác đơn xin nghỉ của mình hoặc lớp/buổi học được phân công. Quản lý chỉ được xem."), frappe.PermissionError)


def query_conditions(user=None):
    user = user or frappe.session.user
    if user == "Administrator" or set(frappe.get_roles(user)).intersection({"System Manager", "Education Manager"}):
        return ""
    esc = frappe.db.escape(user)
    employee_join = "LEFT JOIN `tabEmployee` e ON e.name=i.employee" if frappe.db.table_exists("Employee") else ""
    employee_match = " OR e.user_id={u}".format(u=esc) if employee_join else ""
    return """(
        student IN (SELECT name FROM `tabStudent` WHERE `user`={u} OR student_email_id={u})
        OR student IN (SELECT parent FROM `tabStudent Guardian` WHERE parenttype='Student' AND guardian IN
            ({guardians}))
        OR course_schedule IN (
            SELECT cs.name FROM `tabCourse Schedule` cs JOIN `tabInstructor` i ON i.name=cs.instructor
            {employee_join} WHERE i.custom_email={u}{employee_match})
        OR student_group IN (
            SELECT gi.parent FROM `tabStudent Group Instructor` gi JOIN `tabInstructor` i ON i.name=gi.instructor
            {employee_join} WHERE gi.parenttype='Student Group' AND (i.custom_email={u}{employee_match}))
    )""".format(u=esc, employee_join=employee_join, employee_match=employee_match, guardians=guardian_sql(user))
