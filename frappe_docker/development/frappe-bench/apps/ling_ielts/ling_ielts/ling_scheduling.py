"""Instructor selection and save validation for the Ling IELTS scheduling flow."""
from datetime import time

import frappe
from frappe import _
from frappe.utils import cint, getdate, get_time

REQUIRED_COURSE_SESSIONS = 24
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
    SELECT name
    FROM `tabInstructor Availability`
    WHERE instructor = %(instructor)s
      AND (
          available_date = %(schedule_date)s
          OR day_of_week = %(day_of_week)s
      )
      AND program = %(program)s
      AND from_time <= %(from_time)s
      AND to_time >= %(to_time)s
      AND docstatus < 2
    LIMIT 1
"""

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
            _("Giáo viên chưa đăng ký giờ rảnh cho cấp này hoặc đã có lịch trùng. Hãy chọn lại giáo viên/khung giờ.")
        )

    if doc.is_new() and getattr(doc, "custom_session_status", None) != "Nghỉ - chờ bù":
        summary = _count_group_sessions(doc.student_group)
        if summary["total_valid"] >= REQUIRED_COURSE_SESSIONS:
            frappe.msgprint(
                _("Lưu ý (BR-TCH-04): Lớp {0} hiện đã có {1}/{2} buổi học hợp lệ.").format(
                    doc.student_group, summary["total_valid"], REQUIRED_COURSE_SESSIONS
                ),
                indicator="orange",
                alert=True,
            )


def _count_group_sessions(student_group):
    rows = frappe.db.sql(
        """
        SELECT
            SUM(CASE WHEN IFNULL(custom_session_status, '') != 'Nghỉ - chờ bù' THEN 1 ELSE 0 END) AS total_valid,
            SUM(CASE WHEN custom_session_status = 'Nghỉ - chờ bù' THEN 1 ELSE 0 END) AS pending_makeup
        FROM `tabCourse Schedule`
        WHERE student_group = %s
          AND docstatus < 2
        """,
        (student_group,),
        as_dict=True,
    )
    row = rows[0] if rows else {}
    total_valid = cint(row.get("total_valid") or 0)
    pending_makeup = cint(row.get("pending_makeup") or 0)
    return {
        "total_valid": total_valid,
        "required": REQUIRED_COURSE_SESSIONS,
        "pending_makeup": pending_makeup,
        "is_complete": total_valid == REQUIRED_COURSE_SESSIONS,
    }


@frappe.whitelist()
def get_group_session_summary(student_group):
    """BR-TCH-04: Thống kê số buổi học hợp lệ của lớp so với chuẩn 24 buổi/khóa."""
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
