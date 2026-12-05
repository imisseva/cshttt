"""Scheduled in-app reminders. Pending leave requests remain pending."""
import frappe
from frappe import _
from frappe.utils import now_datetime

from ling_ielts.ling_leave import _get_assigned_instructors, _get_target_session_start


def leave_recipients(doc):
    users = set()
    for instructor in _get_assigned_instructors(doc):
        row = frappe.db.get_value("Instructor", instructor, ["custom_email", "employee"], as_dict=True)
        if not row:
            continue
        email = row.custom_email
        if not email and row.employee:
            email = frappe.db.get_value("Employee", row.employee, "user_id")
        if email:
            user = frappe.db.get_value("User", {"name": email.strip().lower(), "enabled": 1}, "name")
            if user and frappe.has_permission("Student Leave Application", "read", doc=doc, user=user):
                users.add(user)
    return sorted(users)


def notify_overdue_leave_requests():
    """BR-LEAVE-07: one reminder per request, serialized with approval saves."""
    sent = 0
    for name in frappe.get_all("Student Leave Application", filters={"docstatus": 0}, pluck="name", limit_page_length=0):
        frappe.db.savepoint("leave_reminder")
        try:
            frappe.db.sql("SELECT name FROM `tabStudent Leave Application` WHERE name=%s FOR UPDATE", name)
            doc = frappe.get_doc("Student Leave Application", name)
            if doc.docstatus != 0 or (doc.custom_leave_status or "Chờ duyệt") != "Chờ duyệt" or doc.custom_overdue_notified_at:
                continue
            start = _get_target_session_start(doc)
            if start is None or start > now_datetime():
                continue
            recipients = leave_recipients(doc)
            if not recipients:
                continue
            for user in recipients:
                frappe.get_doc({
                    "doctype": "Notification Log", "type": "Alert", "for_user": user,
                    "subject": _("Đơn xin nghỉ {0} đã đến giờ học và đang chờ duyệt").format(doc.name),
                    "document_type": doc.doctype, "document_name": doc.name,
                    "from_user": frappe.session.user,
                }).insert(ignore_permissions=True)
            # Do not save/submit the leave document: approval and attendance
            # remain the responsibility of the assigned instructor.
            doc.db_set("custom_overdue_notified_at", now_datetime(), update_modified=False)
            sent += 1
        except Exception:
            frappe.db.rollback(save_point="leave_reminder")
            frappe.log_error(title="Ling IELTS leave reminder", message=frappe.get_traceback())
    return sent
