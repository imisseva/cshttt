"""Weekly class schedule on Student Group and generation of Course Schedule sessions."""
import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, get_time, strip_html

WEEKDAYS = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")
_DAY_INDEX = {label: idx for idx, label in enumerate(WEEKDAYS)}

MAX_DAYS = 365 * 2
MAX_FAILURES_WITHOUT_PROGRESS = 12
MAX_REPORTED_FAILURES = 30


def validate_weekly_schedule(doc, method=None):
    """Validate the weekly pattern entered on Student Group."""
    slots = doc.get("custom_weekly_schedule") or []
    if not slots:
        return
    assigned = {
        row.instructor
        for row in (doc.get("instructors") or [])
        if getattr(row, "instructor", None)
    }
    seen_days = set()
    for row in slots:
        if not row.day_of_week or not row.from_time or not row.to_time:
            frappe.throw(_("Lịch học tuần: mỗi dòng cần chọn Thứ, giờ bắt đầu và giờ kết thúc."))
        if get_time(row.from_time) >= get_time(row.to_time):
            frappe.throw(
                _("Lịch học tuần: giờ kết thúc phải sau giờ bắt đầu ({0}).").format(row.day_of_week)
            )
        if row.day_of_week in seen_days:
            frappe.throw(
                _("Lịch học tuần: mỗi thứ chỉ được một khung giờ ({0}).").format(row.day_of_week)
            )
        seen_days.add(row.day_of_week)
        if row.instructor and row.instructor not in assigned:
            frappe.throw(
                _("Lịch học tuần: giáo viên {0} chưa được phân công cho lớp.").format(row.instructor)
            )
    if cint(doc.get("custom_total_sessions")) < 1:
        frappe.throw(_("Tổng số buổi phải lớn hơn 0."))


def _first_instructor(group):
    for row in group.get("instructors") or []:
        if getattr(row, "instructor", None):
            return row.instructor
    return None


def _resolve_instructor(group, slot):
    return getattr(slot, "instructor", None) or _first_instructor(group)


def _resolve_room(group, slot):
    return getattr(slot, "room", None) or group.get("custom_default_room")


def _record_failure(failed, cursor, slot, reason):
    if len(failed) < MAX_REPORTED_FAILURES:
        failed.append(
            {
                "date": str(cursor),
                "day": slot.day_of_week,
                "time": "{0} - {1}".format(slot.from_time, slot.to_time),
                "reason": reason,
            }
        )


@frappe.whitelist()
def generate_sessions(student_group):
    """Create Course Schedule rows from the weekly pattern until the class reaches its total."""
    group = frappe.get_doc("Student Group", student_group)
    group.check_permission("write")
    if not frappe.has_permission("Course Schedule", "create"):
        frappe.throw(_("Bạn chưa có quyền xếp lịch."), frappe.PermissionError)

    start = group.get("custom_start_date")
    if not start:
        frappe.throw(_("Hãy nhập Ngày khai giảng cho lớp."))
    total = cint(group.get("custom_total_sessions"))
    if total < 1:
        frappe.throw(_("Tổng số buổi phải lớn hơn 0."))
    slots = group.get("custom_weekly_schedule") or []
    if not slots:
        frappe.throw(_("Hãy nhập Lịch học tuần (các thứ và giờ học)."))
    if not group.get("course"):
        frappe.throw(_("Hãy chọn Course cho lớp."))
    if not group.get("program"):
        frappe.throw(_("Hãy chọn Program cho lớp."))

    by_day = {}
    for slot in slots:
        idx = _DAY_INDEX.get(slot.day_of_week)
        if idx is not None:
            by_day.setdefault(idx, []).append(slot)

    existing = frappe.db.count(
        "Course Schedule", {"student_group": group.name, "docstatus": ["<", 2]}
    )
    remaining = total - existing
    if remaining <= 0:
        return {
            "created": 0,
            "skipped_existing": existing,
            "failed": [],
            "target": total,
            "stopped_early": False,
            "message": _("Lớp đã có đủ {0} buổi.").format(total),
        }

    created = 0
    skipped = 0
    failed = []
    since_progress = 0
    stopped_early = False
    cursor = getdate(start)
    limit = add_days(cursor, MAX_DAYS)

    while created < remaining and cursor <= limit:
        for slot in by_day.get(cursor.weekday(), []):
            if created >= remaining:
                break
            duplicate = frappe.db.exists(
                "Course Schedule",
                {
                    "student_group": group.name,
                    "schedule_date": cursor,
                    "from_time": slot.from_time,
                    "to_time": slot.to_time,
                    "docstatus": ["<", 2],
                },
            )
            if duplicate:
                skipped += 1
                continue

            instructor = _resolve_instructor(group, slot)
            if not instructor:
                _record_failure(failed, cursor, slot, _("Chưa có giáo viên."))
                since_progress += 1
                continue

            doc = frappe.get_doc(
                {
                    "doctype": "Course Schedule",
                    "naming_series": "EDU-CSH-.YYYY.-",
                    "student_group": group.name,
                    "program": group.program,
                    "course": group.course,
                    "instructor": instructor,
                    "schedule_date": cursor,
                    "from_time": slot.from_time,
                    "to_time": slot.to_time,
                    "room": _resolve_room(group, slot),
                }
            )
            frappe.db.savepoint("ling_gen")
            try:
                doc.insert(ignore_permissions=True)
                created += 1
                since_progress = 0
            except Exception as exc:  # keep generating the remaining sessions
                frappe.db.rollback(save_point="ling_gen")
                _record_failure(failed, cursor, slot, strip_html(str(exc))[:240])
                since_progress += 1
        if since_progress >= MAX_FAILURES_WITHOUT_PROGRESS:
            stopped_early = True
            break
        cursor = add_days(cursor, 1)

    frappe.db.commit()
    return {
        "created": created,
        "skipped_existing": skipped,
        "failed": failed,
        "target": total,
        "existing": existing + created,
        "stopped_early": stopped_early,
    }