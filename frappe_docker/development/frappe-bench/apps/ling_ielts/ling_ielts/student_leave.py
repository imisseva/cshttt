"""Session-specific attendance updates without overwriting Present records."""
import frappe
from frappe import _
from frappe.utils import get_link_to_form, getdate, now_datetime
from education.education.doctype.student_leave_application.student_leave_application import StudentLeaveApplication


def guard_attendance(doc, method=None):
    if not doc.course_schedule or doc.docstatus == 2:
        return
    # Serialize attendance creation with schedule cancellation/reconciliation.
    frappe.db.sql("SELECT name FROM `tabCourse Schedule` WHERE name=%s FOR UPDATE", doc.course_schedule)
    frappe.db.sql("SELECT name FROM `tabStudent` WHERE name=%s FOR UPDATE", doc.student)
    other = frappe.db.exists("Student Attendance", {"student": doc.student,
        "course_schedule": doc.course_schedule, "docstatus": ["<", 2], "name": ["!=", doc.name or ""]})
    if other:
        frappe.throw(_("Học viên đã có điểm danh cho buổi học này: {0}").format(other))


class LingStudentLeaveApplication(StudentLeaveApplication):
    def validate_duplicate(self):
        if self.attendance_based_on == "Course Schedule" and self.course_schedule:
            dup = frappe.db.get_value(
                "Student Leave Application",
                {
                    "student": self.student,
                    "attendance_based_on": "Course Schedule",
                    "course_schedule": self.course_schedule,
                    "docstatus": ["<", 2],
                    "custom_leave_status": ["!=", "Từ chối"],
                    "name": ["!=", self.name or ""],
                },
                "name",
            )
            if not dup:
                cs = frappe.db.get_value(
                    "Course Schedule",
                    self.course_schedule,
                    ["student_group", "schedule_date"],
                    as_dict=True,
                )
                if cs and cs.schedule_date:
                    group_filters = {
                        "student": self.student,
                        "attendance_based_on": "Student Group",
                        "from_date": ["<=", cs.schedule_date],
                        "to_date": [">=", cs.schedule_date],
                        "docstatus": ["<", 2],
                        "custom_leave_status": ["!=", "Từ chối"],
                        "name": ["!=", self.name or ""],
                    }
                    if cs.student_group:
                        group_filters["student_group"] = cs.student_group
                    dup = frappe.db.get_value("Student Leave Application", group_filters, "name")
        else:
            if not self.from_date or not self.to_date:
                return
            from_date = getdate(self.from_date)
            to_date = getdate(self.to_date)
            group_clause = "AND student_group = %(student_group)s" if self.student_group else ""
            rows = frappe.db.sql(
                f"""
                SELECT name FROM `tabStudent Leave Application`
                WHERE attendance_based_on = 'Student Group'
                  AND student = %(student)s
                  AND name != %(name)s
                  AND docstatus < 2
                  AND IFNULL(custom_leave_status, 'Chờ duyệt') != 'Từ chối'
                  {group_clause}
                  AND from_date <= %(to_date)s
                  AND to_date >= %(from_date)s
                LIMIT 1
                """,
                {
                    "student": self.student,
                    "name": self.name or "",
                    "student_group": self.student_group,
                    "from_date": from_date,
                    "to_date": to_date,
                },
                as_dict=True,
            )
            dup = rows[0].name if rows else None
            if not dup:
                cs_group_clause = "AND cs.student_group = %(student_group)s" if self.student_group else ""
                cs_rows = frappe.db.sql(
                    f"""
                    SELECT sla.name
                    FROM `tabStudent Leave Application` sla
                    JOIN `tabCourse Schedule` cs ON cs.name = sla.course_schedule
                    WHERE sla.attendance_based_on = 'Course Schedule'
                      AND sla.student = %(student)s
                      AND sla.name != %(name)s
                      AND sla.docstatus < 2
                      AND IFNULL(sla.custom_leave_status, 'Chờ duyệt') != 'Từ chối'
                      {cs_group_clause}
                      AND cs.schedule_date BETWEEN %(from_date)s AND %(to_date)s
                    LIMIT 1
                    """,
                    {
                        "student": self.student,
                        "name": self.name or "",
                        "student_group": self.student_group,
                        "from_date": from_date,
                        "to_date": to_date,
                    },
                    as_dict=True,
                )
                dup = cs_rows[0].name if cs_rows else None

        if dup:
            link = get_link_to_form("Student Leave Application", dup)
            frappe.throw(
                _("Leave application {0} already exists against the student {1}").format(
                    link, frappe.bold(self.student)
                ),
                title=_("Duplicate Entry"),
            )

    def update_attendance(self):
        if self.attendance_based_on == "Course Schedule":
            schedules = [frappe.get_doc("Course Schedule", self.course_schedule)]
        else:
            schedules = [frappe.get_doc("Course Schedule", row.name) for row in frappe.get_all(
                "Course Schedule", filters={"student_group": self.student_group,
                "schedule_date": ["between", [self.from_date, self.to_date]], "docstatus": ["<", 2]},
                fields=["name"], limit_page_length=0)]
        snapshots = []
        frappe.db.sql("SELECT name FROM `tabStudent` WHERE name=%s FOR UPDATE", self.student)
        for schedule in schedules:
            group = frappe.get_doc("Student Group", schedule.student_group)
            if self.student not in {row.student for row in group.students}:
                frappe.throw(_("Học viên không thuộc lớp của buổi học được chọn."))
            existing = frappe.db.exists("Student Attendance", {"student": self.student,
                "course_schedule": schedule.name, "docstatus": ["<", 2]})
            target_status = "Present" if self.mark_as_present else "Leave"
            if existing:
                attendance = frappe.get_doc("Student Attendance", existing)
                if attendance.status == "Present":
                    continue
                if attendance.leave_application and attendance.leave_application != self.name:
                    frappe.throw(_("Điểm danh đã liên kết đơn khác. Cần đối chiếu trước khi duyệt."))
                snapshots.append({"name": attendance.name, "created": False,
                    "status": attendance.status, "leave_application": attendance.leave_application,
                    "applied_status": target_status})
                attendance.db_set({"status": target_status, "leave_application": self.name})
            else:
                attendance = frappe.get_doc({"doctype": "Student Attendance", "student": self.student,
                    "date": schedule.schedule_date, "student_group": schedule.student_group,
                    "course_schedule": schedule.name, "status": target_status, "leave_application": self.name})
                attendance.insert(ignore_permissions=True)
                attendance.submit()
                snapshots.append({"name": attendance.name, "created": True, "applied_status": target_status})
        self.db_set("custom_attendance_restore_data", frappe.as_json(snapshots))

    def cancel_attendance(self):
        if not self.custom_attendance_restore_data:
            if frappe.db.exists("Student Attendance", {"leave_application": self.name, "docstatus": ["<", 2]}):
                frappe.throw(_("Đơn cũ chưa có bản sao điểm danh. Cần đối chiếu thủ công trước khi hủy."))
            return
        frappe.db.sql("SELECT name FROM `tabStudent` WHERE name=%s FOR UPDATE", self.student)
        for row in frappe.parse_json(self.custom_attendance_restore_data):
            attendance = frappe.get_doc("Student Attendance", row["name"])
            if attendance.docstatus == 2:
                continue
            if attendance.status == "Present":
                if attendance.leave_application == self.name:
                    attendance.db_set("leave_application", None)
                continue
            if attendance.leave_application != self.name or attendance.status != row["applied_status"]:
                frappe.throw(_("Điểm danh đã thay đổi sau duyệt. Cần đối chiếu thủ công trước khi hủy."))
            if row["created"]:
                attendance.flags.ignore_permissions = True
                attendance.cancel()
            else:
                attendance.db_set({"status": row["status"], "leave_application": row.get("leave_application")})


def _student_and_guardian_emails(student_id: str) -> list[str]:
    """Lấy danh sách email/user của học viên và các phụ huynh liên kết."""
    emails: set[str] = set()
    student = frappe.db.get_value("Student", student_id, ["student_email_id", "user"], as_dict=True)
    if student:
        for val in (student.student_email_id, student.user):
            if val and "@" in str(val):
                emails.add(str(val).strip().lower())

    guardian_ids = frappe.get_all(
        "Student Guardian",
        filters={"parent": student_id, "parenttype": "Student"},
        pluck="guardian",
    )
    if guardian_ids:
        for row in frappe.get_all(
            "Guardian",
            filters={"name": ["in", guardian_ids]},
            fields=["email_address", "user"],
        ):
            for val in (row.email_address, row.user):
                if val and "@" in str(val):
                    emails.add(str(val).strip().lower())
    return sorted(emails)


def on_course_schedule_rescheduled(doc, method=None):
    """Hủy/đóng đơn xin nghỉ gắn với buổi học khi lịch học thay đổi và gửi thông báo."""
    if doc.is_new() or doc.docstatus == 2:
        return
    if not any(doc.has_value_changed(f) for f in ("schedule_date", "from_time", "to_time")):
        return

    from ling_ielts.ling_online import _create_in_app_notifications

    leave_rows = frappe.get_all(
        "Student Leave Application",
        filters={
            "attendance_based_on": "Course Schedule",
            "course_schedule": doc.name,
            "docstatus": ["<", 2],
        },
        fields=["name", "docstatus", "custom_leave_status"],
        limit_page_length=0,
    )
    if not leave_rows:
        return

    subject_tpl = _("Đơn xin nghỉ {0} đã bị hủy do đổi lịch học")
    desc = _(
        "Buổi học {0} đã đổi sang ngày {1} ({2} - {3}). "
        "Đơn xin nghỉ cũ đã được hủy; vui lòng tạo đơn mới nếu bạn vẫn cần nghỉ."
    ).format(doc.name, doc.schedule_date, doc.from_time, doc.to_time)

    for row in leave_rows:
        if row.docstatus == 0 and (row.custom_leave_status or "Chờ duyệt") == "Từ chối":
            continue
        sla = frappe.get_doc("Student Leave Application", row.name)
        if sla.docstatus == 1:
            sla.flags.ignore_permissions = True
            sla.cancel()
        else:
            sla.db_set(
                {
                    "custom_leave_status": "Từ chối",
                    "custom_processed_by": frappe.session.user,
                    "custom_processed_at": now_datetime(),
                }
            )
            sla.add_comment("Info", _("Đơn đã đóng tự động do buổi học {0} thay đổi lịch.").format(doc.name))

        recipients = _student_and_guardian_emails(sla.student)
        if recipients:
            _create_in_app_notifications(
                recipients,
                subject_tpl.format(sla.name),
                desc,
                "Student Leave Application",
                sla.name,
            )
