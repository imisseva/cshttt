"""Transactional snapshots and rollback for instructor schedule changes."""
import json

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

FIELDS = ("schedule_date", "from_time", "to_time", "instructor", "room", "custom_is_online", "custom_session_status")


def values(doc):
    return json.loads(frappe.as_json({field: doc.get(field) for field in FIELDS}))


def lock_schedule(name):
    frappe.db.sql("SELECT name FROM `tabCourse Schedule` WHERE name=%s FOR UPDATE", name)
    return frappe.get_doc("Course Schedule", name)


def capture_before(request):
    schedule = lock_schedule(request.course_schedule)
    existing = frappe.db.exists("Instructor Reschedule Request", {
        "course_schedule": schedule.name, "docstatus": 1,
        "status": "Chấp thuận", "name": ["!=", request.name],
    })
    if existing:
        frappe.throw(_("Buổi học đã có yêu cầu đổi lịch đang hiệu lực. Hãy xử lý yêu cầu đó trước."))
    request.db_set("original_schedule_data", frappe.as_json(values(schedule)))


def capture_after(request):
    request.db_set("applied_schedule_data", frappe.as_json(values(frappe.get_doc("Course Schedule", request.course_schedule))))


def rollback_schedule(request):
    if request.status != "Chấp thuận":
        return
    from ling_ielts.reschedule_reconciliation import review_context, KEEP
    review = review_context.get()
    review = review if review and review["name"] == request.name else None
    if review and review["decision"] == KEEP:
        return  # The manager explicitly retained actual schedules and attendance.
    original = frappe.parse_json(request.original_schedule_data) if request.original_schedule_data else None
    if not original and review:
        original = review["original"]
    if not original or (not request.applied_schedule_data and not review):
        frappe.throw(_("Yêu cầu cũ chưa có bản sao lịch. Quản lý hãy dùng nút Đối chiếu và hủy đơn."))
    schedule = lock_schedule(request.course_schedule)
    applied = frappe.parse_json(request.applied_schedule_data) if request.applied_schedule_data else values(schedule)
    if values(schedule) != applied:
        frappe.throw(_("Lịch đã thay đổi sau khi duyệt yêu cầu. Không thể tự động ghi đè."))
    names = [schedule.name]
    if request.makeup_course_schedule:
        names.append(request.makeup_course_schedule)
    for name in names:
        target = lock_schedule(name)
        if frappe.db.exists("Student Attendance", {"course_schedule": name, "docstatus": ["<", 2]}):
            frappe.throw(_("Buổi học đã có điểm danh. Quản lý hãy dùng nút Đối chiếu và hủy đơn để quyết định giữ lịch sử."))
        if get_datetime(f"{target.schedule_date} {target.from_time}") <= now_datetime():
            frappe.throw(_("Buổi học đã đến giờ bắt đầu. Không thể tự động hoàn nguyên; quản lý hãy dùng nút Đối chiếu và hủy đơn."))
    if get_datetime(f"{original['schedule_date']} {original['from_time']}") <= now_datetime():
        frappe.throw(_("Lịch gốc đã qua giờ học. Quản lý hãy dùng nút Đối chiếu và hủy đơn để quyết định giữ lịch sử."))
    if request.makeup_course_schedule:
        makeup = frappe.get_doc("Course Schedule", request.makeup_course_schedule)
        request.db_set("cancelled_makeup_data", frappe.as_json(makeup.as_dict()))
        request.db_set("makeup_course_schedule", None)
        # Course Schedule is not submittable. Delete only the unused future
        # draft, retaining its complete contents in this cancelled request.
        frappe.delete_doc("Course Schedule", makeup.name, ignore_permissions=True)
    schedule.update(original)
    schedule.save(ignore_permissions=True)
