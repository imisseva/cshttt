"""Session-specific attendance updates without overwriting Present records."""
import frappe
from frappe import _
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
