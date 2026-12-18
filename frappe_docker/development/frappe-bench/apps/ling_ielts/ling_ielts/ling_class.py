"""Weekly class schedule on Student Group and generation of Course Schedule sessions."""
import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, get_time, strip_html, now_datetime, get_datetime
from ling_ielts.ling_scheduling import _count_group_sessions, is_available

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
    allowed_courses = set(_courses(doc)) if doc.get("program") else None
    slots_by_day = {}
    for row in slots:
        if row.day_of_week not in _DAY_INDEX or not row.from_time or not row.to_time:
            frappe.throw(_("Lịch học tuần: mỗi dòng cần chọn Thứ, giờ bắt đầu và giờ kết thúc."))
        start, end = get_time(row.from_time), get_time(row.to_time)
        if start >= end:
            frappe.throw(
                _("Lịch học tuần: giờ kết thúc phải sau giờ bắt đầu ({0}).").format(row.day_of_week)
            )
        day_slots = slots_by_day.setdefault(row.day_of_week, [])
        if any(start < prev_end and end > prev_start for prev_start, prev_end in day_slots):
            frappe.throw(
                _("Lịch học tuần: các ca trong {0} bị trùng khung giờ.").format(row.day_of_week)
            )
        day_slots.append((start, end))
        if row.instructor and row.instructor not in assigned:
            frappe.throw(
                _("Lịch học tuần: giáo viên {0} chưa được phân công cho lớp.").format(row.instructor)
            )
        if getattr(row, "course", None) and allowed_courses is not None and row.course not in allowed_courses:
            frappe.throw(
                _("Lịch học tuần: môn {0} không thuộc chương trình của lớp.").format(row.course)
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


def _check_group(group):
    group.check_permission("write")
    if not frappe.has_permission("Course Schedule", "create"):
        frappe.throw(_("Bạn chưa có quyền xếp lịch."), frappe.PermissionError)
    if group.disabled or not group.program:
        frappe.throw(_("Cần chọn lớp đang hoạt động có chương trình học."))
    validate_weekly_schedule(group)


def _courses(group):
    if group.group_based_on == "Course" and group.course:
        names = [group.course]
    else:
        program = frappe.get_doc("Program", group.program)
        program.check_permission("read")
        names = [row.course for row in program.courses if row.course]
    if not names:
        frappe.throw(_("Hãy thêm môn học vào chương trình {0} trước.").format(group.program))
    return frappe.get_list("Course", filters={"name": ["in", names]}, pluck="name",
                           order_by="name asc", limit=0)


@frappe.whitelist()
def generation_options(student_group):
    group = frappe.get_doc("Student Group", student_group)
    _check_group(group)
    return {**_count_group_sessions(group.name), "courses": _courses(group)}


def _slots_for_course(group, course):
    slots = group.custom_weekly_schedule or []
    specific = [s for s in slots if getattr(s, "course", None) == course]
    if specific:
        return specific
    shared = [s for s in slots if not getattr(s, "course", None)]
    if shared:
        return shared
    frappe.throw(
        _("Hãy thêm khung giờ cho môn {0} hoặc để trống cột Môn học trong Lịch học tuần.").format(course)
    )


@frappe.whitelist(methods=["POST"])
def generate_sessions(student_group, course=None, start_date=None, room=None):
    """Lock before counting so concurrent clicks cannot both fill the same gap."""
    group = frappe.get_doc("Student Group", student_group, for_update=True)
    _check_group(group)
    total = cint(group.custom_total_sessions)
    slots = group.custom_weekly_schedule
    if not slots or total < 1:
        frappe.throw(_("Hãy nhập lịch học tuần và tổng số buổi trước."))
    courses = _courses(group)
    course = course or (group.course if group.group_based_on == "Course" else None)
    course = course or (courses[0] if len(courses) == 1 else None)
    if course not in courses:
        frappe.throw(_("Chọn môn học thuộc chương trình của lớp."))
    summary = _count_group_sessions(group.name, lock=True)
    valid_dates = {getdate(d) for d in summary.get("valid_dates", ())}
    existing = summary.get("by_course", {}).get(course, 0)
    remaining = max(0, total - existing)
    if not remaining:
        return {"created": 0, "existing": existing, "target": total, "remaining": 0,
                "class_days": len(valid_dates), "course": course, "failed": [],
                "skipped_existing": 0, "skipped_busy": 0, "skipped_day_limit": 0, "stopped_early": False}
    course_slots = _slots_for_course(group, course)
    start = group.custom_start_date or start_date
    if not start:
        frappe.throw(_("Hãy nhập ngày khai giảng."))
    now = now_datetime()
    cursor = max(getdate(start), now.date())
    limit = add_days(cursor, MAX_DAYS)
    if group.academic_term:
        first, last = frappe.db.get_value("Academic Term", group.academic_term,
                                          ["term_start_date", "term_end_date"])
    elif group.academic_year:
        first, last = frappe.db.get_value("Academic Year", group.academic_year,
                                          ["year_start_date", "year_end_date"])
    else:
        frappe.throw(_("Lớp cần có học kỳ hoặc năm học."))
    if not first or not last or not first <= getdate(start) <= last or cursor > last:
        frappe.throw(_("Kiểm tra ngày khai giảng và thời gian còn lại của học kỳ."))
    limit = min(limit, last)
    if room:
        frappe.get_doc("Room", room).check_permission("read")
    if not group.custom_start_date or (room and not group.custom_default_room):
        group.custom_start_date = getdate(start)
        group.custom_default_room = group.custom_default_room or room
        group.save()

    by_day = {}
    for slot in course_slots:
        if not _resolve_room(group, slot) or not _resolve_instructor(group, slot):
            frappe.throw(_("Thiếu phòng hoặc giáo viên cho {0}.").format(slot.day_of_week))
        by_day.setdefault(_DAY_INDEX[slot.day_of_week], []).append(slot)
    for day_slots in by_day.values():
        day_slots.sort(key=lambda s: get_time(s.from_time))

    created = skipped = busy = day_limit = errors = 0
    failed = []
    while created < remaining and cursor <= limit:
        date = cursor
        cursor = add_days(cursor, 1)
        if len(valid_dates) >= total and valid_dates and date > max(valid_dates):
            break
        day_slots = by_day.get(date.weekday())
        if not day_slots:
            continue
        for slot in day_slots:
            if created >= remaining:
                break
            if get_datetime(f"{date} {slot.from_time}") <= now:
                continue
            if date not in valid_dates and len(valid_dates) >= total:
                day_limit += 1
                _record_failure(
                    failed, date, slot,
                    _("Lớp đã đủ {0} ngày học; chỉ xếp thêm môn vào các ngày đã có.").format(total),
                )
                continue
            if frappe.db.exists("Course Schedule", {"student_group": group.name, "schedule_date": date,
                    "from_time": ["<", slot.to_time], "to_time": [">", slot.from_time], "docstatus": ["<", 2]}):
                skipped += 1
                continue
            instructor = _resolve_instructor(group, slot)
            params = dict(instructor=instructor, program=group.program, schedule_date=date,
                          from_time=slot.from_time, to_time=slot.to_time, current_schedule="")
            if not is_available(params):
                busy += 1
                _record_failure(failed, date, slot, _("Giáo viên chưa đăng ký rảnh hoặc trùng lịch."))
                continue
            doc = frappe.get_doc(dict(doctype="Course Schedule", naming_series="EDU-CSH-.YYYY.-",
                student_group=group.name, program=group.program, course=course, instructor=instructor,
                schedule_date=date, from_time=slot.from_time, to_time=slot.to_time,
                room=_resolve_room(group, slot), custom_session_status="Đã xếp"))
            frappe.db.savepoint("ling_gen")
            messages = len(frappe.local.message_log)
            try:
                doc.insert()
                created += 1
                valid_dates.add(date)
                errors = 0
            except frappe.PermissionError:
                raise
            except frappe.ValidationError as exc:
                frappe.db.rollback(save_point="ling_gen")
                del frappe.local.message_log[messages:]
                _record_failure(failed, date, slot, strip_html(str(exc))[:240])
                errors += 1
                if errors >= MAX_FAILURES_WITHOUT_PROGRESS:
                    break
        if errors >= MAX_FAILURES_WITHOUT_PROGRESS:
            break

    return {"created": created, "existing": existing + created, "target": total,
            "remaining": remaining - created, "class_days": len(valid_dates), "course": course,
            "skipped_existing": skipped, "skipped_busy": busy, "skipped_day_limit": day_limit,
            "failed": failed, "stopped_early": errors >= MAX_FAILURES_WITHOUT_PROGRESS}
