"""Manager-reviewed cancellation; preserve executed lessons and the evidence."""
import hashlib
import json
from contextvars import ContextVar

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, get_time, now_datetime

from ling_ielts.reschedule_audit import FIELDS, lock_schedule, values

review_context = ContextVar("ling_reschedule_review", default=None)
KEEP = "Giữ nguyên lịch và điểm danh"
RESTORE = "Khôi phục lịch gốc"
PROTECTED = ("original_schedule_data", "applied_schedule_data", "cancelled_makeup_data",
             "cancellation_decision", "cancellation_review_reason", "cancellation_reviewed_by",
             "cancellation_reviewed_at", "cancellation_review_data")


def protect_audit(doc):
    stored = frappe.db.get_value(doc.doctype, doc.name, list(PROTECTED), as_dict=True) if not doc.is_new() else None
    for field in PROTECTED:
        actual = doc.get(field) or None
        expected = (stored.get(field) or None) if stored else None
        if str(actual) != str(expected):
            frappe.throw(_("Bản sao lịch và hồ sơ đối chiếu chỉ được ghi bởi hệ thống."))


def _request(name, permission="read"):
    if not {"System Manager", "Education Manager"}.intersection(frappe.get_roles()):
        frappe.throw(_("Chỉ quản lý được đối chiếu hủy đơn."), frappe.PermissionError)
    frappe.db.sql("SELECT name FROM `tabInstructor Reschedule Request` WHERE name=%s FOR UPDATE", name)
    doc = frappe.get_doc("Instructor Reschedule Request", name)
    doc.check_permission(permission)
    return doc


def _evidence(doc):
    schedules, attendance = [], []
    for name in sorted(set(filter(None, [doc.course_schedule, doc.makeup_course_schedule]))):
        schedules.append(lock_schedule(name).as_dict())
        # Serialize attendance changes with reconciliation and retain cancelled rows too.
        frappe.db.sql("SELECT name FROM `tabStudent Attendance` WHERE course_schedule=%s FOR UPDATE", name)
        for row in frappe.get_all("Student Attendance", filters={"course_schedule": name}, pluck="name", order_by="name"):
            attendance.append(frappe.get_doc("Student Attendance", row).as_dict())
    return json.loads(frappe.as_json({
        "request": doc.as_dict(), "schedules": schedules, "attendance": attendance,
    }))


def _fingerprint(evidence):
    return hashlib.sha256(json.dumps(evidence, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _blockers(doc, evidence):
    blockers = []
    if not doc.original_schedule_data or not doc.applied_schedule_data:
        blockers.append(_("Thiếu bản sao lịch trước/sau thay đổi; cần xác nhận lịch gốc nếu muốn khôi phục."))
    applied = frappe.parse_json(doc.applied_schedule_data) if doc.applied_schedule_data else None
    for schedule in evidence["schedules"]:
        if schedule["name"] == doc.course_schedule and applied and values(schedule) != applied:
            blockers.append(_("Lịch hiện tại khác bản sao sau duyệt."))
        if get_datetime(f"{schedule['schedule_date']} {schedule['from_time']}") <= now_datetime():
            blockers.append(_("Buổi {0} đã đến giờ hoặc đã qua giờ học.").format(schedule["name"]))
    if any(row["docstatus"] < 2 for row in evidence["attendance"]):
        blockers.append(_("Có điểm danh còn hiệu lực; không được tự động xóa/hoàn nguyên."))
    original = frappe.parse_json(doc.original_schedule_data) if doc.original_schedule_data else None
    if original and get_datetime(f"{original['schedule_date']} {original['from_time']}") <= now_datetime():
        blockers.append(_("Lịch gốc đã qua giờ bắt đầu."))
    return blockers


@frappe.whitelist()
def inspect_cancellation(name):
    doc = _request(name)
    evidence = _evidence(doc)
    return {
        "fingerprint": _fingerprint(evidence), "blockers": _blockers(doc, evidence),
        "missing_original": not bool(doc.original_schedule_data),
        "original": frappe.parse_json(doc.original_schedule_data) if doc.original_schedule_data else None,
        "schedules": [{"name": row["name"], **values(row)} for row in evidence["schedules"]],
        "attendance": [{key: row.get(key) for key in ("name", "student", "course_schedule", "status", "docstatus")} for row in evidence["attendance"]],
    }


def _reviewed_original(raw):
    data = frappe.parse_json(raw) if raw else {}
    if not isinstance(data, dict) or set(data) != set(FIELDS):
        frappe.throw(_("Cần điền đầy đủ lịch gốc, trạng thái và hình thức học đã đối chiếu."))
    if not all(data.get(key) for key in ("schedule_date", "from_time", "to_time", "instructor", "custom_session_status")):
        frappe.throw(_("Thiếu ngày, giờ, giáo viên hoặc trạng thái lịch gốc."))
    get_datetime(f"{data['schedule_date']} {data['from_time']}")
    if get_time(data["to_time"]) <= get_time(data["from_time"]):
        frappe.throw(_("Giờ kết thúc lịch gốc phải sau giờ bắt đầu."))
    data["custom_is_online"] = cint(data["custom_is_online"])
    if data["custom_is_online"] not in (0, 1):
        frappe.throw(_("Hình thức online không hợp lệ."))
    # Link and scheduling validations run again when Course Schedule is saved.
    return data


@frappe.whitelist()
def reconcile_and_cancel(name, fingerprint, decision, reason, confirmed=0, original=None):
    """Cancel inside one transaction; the bypass exists only in this call context."""
    frappe.db.savepoint("reschedule_review")
    token = None
    try:
        doc = _request(name, "cancel")
        if doc.docstatus != 1 or doc.status != "Chấp thuận":
            frappe.throw(_("Chỉ đối chiếu hủy đơn đã duyệt, còn hiệu lực."))
        if decision not in (KEEP, RESTORE) or not cint(confirmed) or not reason or not reason.strip():
            frappe.throw(_("Chọn cách xử lý, ghi lý do/căn cứ và xác nhận đã đối chiếu."))
        evidence = _evidence(doc)
        if _fingerprint(evidence) != fingerprint:
            frappe.throw(_("Dữ liệu đã thay đổi. Đóng hộp thoại và đối chiếu lại trước khi hủy."))
        reviewed_original = None
        if decision == RESTORE and not doc.original_schedule_data:
            reviewed_original = _reviewed_original(original)
        audit = {"decision": decision, "reason": reason.strip(), "reviewed_by": frappe.session.user,
                 "reviewed_at": str(now_datetime()), "before": evidence,
                 "reviewed_original": reviewed_original, "warnings": _blockers(doc, evidence)}
        token = review_context.set({"name": doc.name, "decision": decision, "original": reviewed_original})
        doc.cancel()
        doc.db_set({"cancellation_decision": decision, "cancellation_review_reason": reason.strip(),
                    "cancellation_reviewed_by": frappe.session.user, "cancellation_reviewed_at": audit["reviewed_at"],
                    "cancellation_review_data": frappe.as_json(audit)})
        doc.add_comment("Info", _("Đối chiếu hủy đơn: {0}. Lịch sử xử lý được lưu trong phần Đối chiếu hủy đơn.").format(decision))
        return {"name": doc.name, "docstatus": doc.docstatus, "decision": decision}
    except Exception:
        frappe.db.rollback(save_point="reschedule_review")
        raise
    finally:
        if token is not None:
            review_context.reset(token)
