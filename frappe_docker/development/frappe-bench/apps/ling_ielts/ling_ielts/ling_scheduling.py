"""Instructor selection and save validation for the Ling IELTS scheduling flow."""
from datetime import time

import frappe
from frappe import _
from frappe.utils import cint, getdate, get_time

EXCLUDED_SESSIONS = ("Nghỉ - chờ bù", "Đã hủy", "Hủy")
WEEKDAYS = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")


def normalize_window(schedule_date, from_time, to_time):
    if any(value in (None, "") for value in (schedule_date, from_time, to_time)):
        frappe.throw(_("Hãy chọn ngày học, giờ bắt đầu và giờ kết thúc."))

    date = getdate(schedule_date)
    start = get_time(from_time)
    end = get_time(to_time)
    if not time.min <= start < end <= time.max:
        frappe.throw(_("Giờ kết thúc phải sau giờ bắt đầu trong cùng một ngày."))
    return date, start, end


def get_group_context(student_group):
    group = frappe.get_doc("Student Group", student_group)
    group.check_permission("read")
    if not group.program:
        frappe.throw(_("Hãy chọn Program cho lớp trong Student Group."))

    assigned = {row.instructor for row in group.instructors if row.instructor}
    if not assigned:
        frappe.throw(_("Hãy phân công giáo viên trong bảng Instructors của Student Group."))
    return group.program, assigned


AVAILABILITY_SQL = """
    SELECT a.name
    FROM `tabInstructor Availability` a
    LEFT JOIN `tabInstructor Availability Slot` s
      ON s.parent = a.name AND s.parenttype = 'Instructor Availability' AND s.parentfield = 'slots'
    WHERE a.instructor = %(instructor)s AND a.docstatus < 2
      AND (
        (s.name IS NULL AND (a.available_date = %(schedule_date)s OR a.day_of_week = %(day_of_week)s)
          AND a.from_time <= %(from_time)s AND a.to_time >= %(to_time)s)
        OR
        ((s.available_date = %(schedule_date)s OR s.day_of_week = %(day_of_week)s)
          AND (s.all_day = 1 OR (s.from_time <= %(from_time)s AND s.to_time >= %(to_time)s)))
      )
    LIMIT 1
"""


def matches_program(levels, program):
    return bool(program) and program in {item.strip() for item in (levels or "").replace(",", ";").split(";")}


def can_teach(instructor, program):
    return matches_program(frappe.db.get_value("Instructor", instructor, "custom_teaching_levels"), program)


def availability_dates(instructor, program, start, end):
    """Expand only the requested term for rescheduling suggestions."""
    from datetime import timedelta

    if not can_teach(instructor, program):
        return []
    records = frappe.db.sql("""
        SELECT a.available_date, a.day_of_week, a.from_time, a.to_time,
               s.name AS slot, s.available_date AS slot_date, s.day_of_week AS weekday,
               s.from_time AS slot_start, s.to_time AS slot_end, s.all_day
        FROM `tabInstructor Availability` a
        LEFT JOIN `tabInstructor Availability Slot` s
          ON s.parent = a.name AND s.parenttype = 'Instructor Availability' AND s.parentfield = 'slots'
        WHERE a.instructor = %s AND a.docstatus < 2
    """, (instructor,), as_dict=True)
    results = []
    for row in records:
        if row.slot:
            row.available_date, row.day_of_week = row.slot_date, row.weekday
            row.from_time, row.to_time = row.slot_start, row.slot_end
        dates = set()
        if row.available_date and start <= row.available_date <= end:
            dates.add(row.available_date)
        if row.day_of_week in WEEKDAYS:
            date = start + timedelta(days=(WEEKDAYS.index(row.day_of_week) - start.weekday()) % 7)
            while date <= end:
                dates.add(date)
                date += timedelta(days=7)
        for date in dates:
            results.append(frappe._dict(available_date=date, all_day=row.all_day,
                                        from_time=row.from_time, to_time=row.to_time))
    return sorted(results, key=lambda r: (r.available_date, str(r.from_time)))


COURSE_CONFLICT_SQL = """
    SELECT name
    FROM `tabCourse Schedule`
    WHERE instructor = %(instructor)s
      AND schedule_date = %(schedule_date)s
      AND docstatus < 2
      AND name != %(current_schedule)s
      AND from_time < %(to_time)s
      AND to_time > %(from_time)s
    LIMIT 1
"""

ASSESSMENT_CONFLICT_SQL = """
    SELECT name
    FROM `tabAssessment Plan`
    WHERE (supervisor = %(instructor)s OR examiner = %(instructor)s)
      AND schedule_date = %(schedule_date)s
      AND docstatus < 2
      AND from_time < %(to_time)s
      AND to_time > %(from_time)s
    LIMIT 1
"""


def _build_availability_params(instructor, program, date, from_time, to_time, current_schedule=""):
    return {
        "instructor": instructor,
        "program": program,
        "schedule_date": date,
        "day_of_week": WEEKDAYS[date.weekday()],
        "from_time": from_time,
        "to_time": to_time,
        "current_schedule": current_schedule,
    }


def is_available(parameters, *, lock=False):
    if not can_teach(parameters["instructor"], parameters["program"]):
        return False
    # Reschedule suggestions pass dates without a weekday.
    parameters = {**parameters, "day_of_week": WEEKDAYS[getdate(parameters["schedule_date"]).weekday()]}
    # Locking reads see the latest committed bookings when validating a save.
    suffix = " FOR UPDATE" if lock else ""
    if not frappe.db.sql(AVAILABILITY_SQL + suffix, parameters):
        return False
    if frappe.db.sql(COURSE_CONFLICT_SQL + suffix, parameters):
        return False
    return not frappe.db.sql(ASSESSMENT_CONFLICT_SQL + suffix, parameters)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def instructor_query(doctype, txt, searchfield, start, page_len, filters):
    if doctype != "Instructor":
        frappe.throw(_("Loại dữ liệu tìm kiếm không hợp lệ."))
    if not (
        frappe.has_permission("Course Schedule", "create")
        or frappe.has_permission("Course Schedule", "write")
    ):
        frappe.throw(_("Bạn chưa có quyền xếp lịch."), frappe.PermissionError)
    if not frappe.has_permission("Instructor Availability", "read"):
        frappe.throw(_("Bạn cần quyền đọc Instructor Availability."), frappe.PermissionError)

    filters = frappe.parse_json(filters) or {}
    required = ("student_group", "schedule_date", "from_time", "to_time")
    if any(filters.get(field) in (None, "") for field in required):
        return []

    date, from_time, to_time = normalize_window(
        filters["schedule_date"], filters["from_time"], filters["to_time"]
    )
    program, assigned = get_group_context(filters["student_group"])

    current_schedule = filters.get("current_schedule") or ""
    if current_schedule:
        frappe.get_doc("Course Schedule", current_schedule).check_permission("write")

    teachers = frappe.get_list(
        "Instructor",
        filters={"name": ["in", sorted(assigned)], "status": "Active"},
        or_filters={"name": ["like", f"%{txt}%"], "instructor_name": ["like", f"%{txt}%"]},
        fields=["name", "instructor_name"],
        order_by="instructor_name asc, name asc",
        limit_page_length=0,
    )
    available = []
    for teacher in teachers:
        parameters = _build_availability_params(
            teacher.name, program, date, from_time, to_time, current_schedule
        )
        if is_available(parameters):
            available.append([teacher.name, teacher.instructor_name])

    offset = max(0, cint(start))
    page_size = min(100, max(1, cint(page_len) or 20))
    return available[offset : offset + page_size]


def validate_course_schedule(doc, method=None):
    scheduling_fields = ("student_group", "schedule_date", "from_time", "to_time", "instructor")
    if not doc.is_new() and not any(doc.has_value_changed(field) for field in scheduling_fields):
        return

    if not doc.student_group or not doc.instructor:
        frappe.throw(_("Hãy chọn lớp và giáo viên trước khi lưu lịch."))
    date, from_time, to_time = normalize_window(doc.schedule_date, doc.from_time, doc.to_time)
    program, assigned = get_group_context(doc.student_group)
    if doc.instructor not in assigned:
        frappe.throw(_("Giáo viên chưa được phân công cho lớp này."))

    # A shared Instructor lock serializes saves through this Course Schedule hook.
    teacher = frappe.db.sql(
        "SELECT status FROM `tabInstructor` WHERE name = %s FOR UPDATE",
        (doc.instructor,),
        as_dict=True,
    )
    if not teacher or teacher[0].status != "Active":
        frappe.throw(_("Giáo viên phải có trạng thái Active."))

    parameters = _build_availability_params(
        doc.instructor,
        program,
        date,
        from_time,
        to_time,
        doc.name if not doc.is_new() else "",
    )
    if not is_available(parameters, lock=True):
        frappe.throw(
            _("Hồ sơ giáo viên chưa có cấp độ này, chưa đăng ký giờ rảnh hoặc đã có lịch trùng. Hãy chọn lại giáo viên/khung giờ.")
        )

    if doc.is_new() and getattr(doc, "custom_session_status", None) not in EXCLUDED_SESSIONS:
        summary = _count_group_sessions(doc.student_group)
        course_count = summary["by_course"].get(getattr(doc, "course", None), summary["total_valid"])
        if summary["required"] and course_count >= summary["required"]:
            frappe.msgprint(
                _("Lưu ý (BR-TCH-04): Lớp {0} ({1}) hiện đã có {2}/{3} buổi học hợp lệ.").format(
                    doc.student_group, getattr(doc, "course", None) or _("Chung"), course_count, summary["required"]
                ),
                indicator="orange",
                alert=True,
            )


def _count_group_sessions(student_group, *, lock=False):
    required = cint(frappe.db.get_value("Student Group", student_group, "custom_total_sessions"))
    rows = frappe.db.sql(
        """SELECT schedule_date, course, custom_session_status FROM `tabCourse Schedule`
           WHERE student_group = %s AND docstatus < 2""" + (" FOR UPDATE" if lock else ""),
        (student_group,),
    )
    valid_total = 0
    by_course = {}
    pending_makeup = 0
    for _schedule_date, course, status in rows:
        if status == "Nghỉ - chờ bù":
            pending_makeup += 1
        if status not in EXCLUDED_SESSIONS:
            valid_total += 1
            if course:
                by_course[course] = by_course.get(course, 0) + 1
    expected_total = required * max(1, len(by_course)) if required else 0
    is_complete = bool(
        required > 0
        and valid_total > 0
        and (all(cnt == required for cnt in by_course.values()) if by_course else valid_total == required)
    )
    return {
        "total_valid": valid_total,
        "expected_total": expected_total,
        "required": required,
        "pending_makeup": pending_makeup,
        "is_complete": is_complete,
        "by_course": by_course,
    }


@frappe.whitelist()
def get_group_session_summary(student_group):
    """BR-TCH-04: Thống kê số buổi học hợp lệ của lớp so với tổng buổi đã cấu hình."""
    if not student_group:
        return None
    frappe.get_doc("Student Group", student_group).check_permission("read")
    return _count_group_sessions(student_group)


@frappe.whitelist()
def get_assessment_plan_events(start, end, filters=None):
    """Return Assessment Plan events for Calendar view, respecting user permissions."""
    from frappe.utils import get_time

    rows = frappe.get_list(
        "Assessment Plan",
        fields=[
            "name",
            "assessment_name",
            "student_group",
            "course",
            "custom_ling_assessment_kind",
            "schedule_date",
            "from_time",
            "to_time",
        ],
        filters=(frappe.parse_json(filters) or []) + [
            ["Assessment Plan", "schedule_date", "between", [getdate(start), getdate(end)]],
            ["Assessment Plan", "docstatus", "<", 2],
        ],
        order_by="schedule_date asc, from_time asc",
        limit_page_length=0,
    )
    events = []
    for r in rows:
        start_t = get_time(r.from_time) if r.from_time else time(9, 0)
        end_t = get_time(r.to_time) if r.to_time else time(10, 0)
        label = r.assessment_name or r.course or r.name
        if r.student_group:
            label = f"{r.student_group}: {label}"
        events.append({
            "name": r.name,
            "title": label,
            "from_time": f"{r.schedule_date} {start_t.strftime('%H:%M:%S')}",
            "to_time": f"{r.schedule_date} {end_t.strftime('%H:%M:%S')}",
            "allDay": 0,
        })
    return events


def notify_assessment_plan_created(doc, method=None):
    """Send in-app notification to students and guardians when an Assessment Plan is submitted."""
    if not getattr(doc, "student_group", None):
        return
    from frappe.utils import format_date
    from ling_ielts.ling_online import _create_in_app_notifications, _get_student_and_guardian_emails, _to_hhmm

    student_emails, guardian_emails = _get_student_and_guardian_emails(doc.student_group)
    recipients = sorted(set(student_emails) | set(guardian_emails))
    if not recipients:
        return
    date_label = format_date(doc.schedule_date) if doc.schedule_date else ""
    time_label = f"{_to_hhmm(doc.from_time)}–{_to_hhmm(doc.to_time)}" if doc.from_time else ""
    title = doc.assessment_name or doc.course or doc.name
    when = " ".join(p for p in (date_label, time_label) if p)
    subject = f"Lịch thi mới: {title}" + (f" ({when})" if when else "")
    parts = [f"Lớp: {doc.student_group}"]
    if getattr(doc, "custom_ling_assessment_kind", None):
        parts.append(f"Loại: {doc.custom_ling_assessment_kind}")
    if getattr(doc, "room", None):
        parts.append(f"Phòng: {doc.room}")
    if getattr(doc, "custom_description", None):
        parts.append(f"Mô tả: {doc.custom_description}")
    _create_in_app_notifications(recipients, subject, " · ".join(parts), "Assessment Plan", doc.name)
