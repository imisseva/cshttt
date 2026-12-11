"""Schedule-first attendance, scoped to the actual assigned instructor."""
import frappe
from frappe.utils import getdate, nowdate
from ling_ielts.role_access import persona, instructor_sql


def check_actor():
    if persona() not in {"teacher", "manager"}:
        frappe.throw("Chỉ giáo viên hoặc quản lý được điểm danh.", frappe.PermissionError)
    frappe.has_permission("Student Attendance", "read", throw=True)


def check_schedule(name):
    check_actor()
    doc = frappe.get_doc("Course Schedule", name)
    doc.check_permission("read")
    if persona() == "teacher" and not frappe.db.sql(
        f"SELECT name FROM `tabInstructor` WHERE name=%s AND name IN ({instructor_sql(frappe.session.user)})", (doc.instructor,)
    ):
        frappe.throw("Buổi học không được phân công cho bạn.", frappe.PermissionError)
    if doc.docstatus == 2 or doc.get("custom_session_status") == "Nghỉ - chờ bù":
        frappe.throw("Buổi học đã hủy hoặc đang chờ dạy bù.")
    return doc


@frappe.whitelist()
def classes(date=None):
    check_actor()
    filters = {"schedule_date": getdate(date or nowdate()), "docstatus": ["!=", 2]}
    if persona() == "teacher":
        instructors = frappe.db.sql(instructor_sql(frappe.session.user), pluck=True)
        if not instructors:
            return []
        filters["instructor"] = ["in", instructors]
    rows = frappe.get_list("Course Schedule", filters=filters,
        fields=["name", "student_group", "course", "from_time", "to_time", "instructor_name", "custom_session_status"],
        order_by="from_time asc", limit_page_length=0)
    return [row for row in rows if row.custom_session_status != "Nghỉ - chờ bù"]


@frappe.whitelist()
def roster(course_schedule):
    doc = check_schedule(course_schedule)
    rows = frappe.get_all("Student Group Student", filters={"parent": doc.student_group,
        "parenttype": "Student Group", "active": 1}, fields=["student", "student_name"], order_by="idx")
    existing = {r.student: r.status for r in frappe.get_all("Student Attendance",
        filters={"course_schedule": doc.name, "docstatus": ["!=", 2]}, fields=["student", "status"])}
    for row in rows:
        row.status = existing.get(row.student)
    return rows


@frappe.whitelist()
def save(course_schedule, students):
    doc = check_schedule(course_schedule)
    frappe.has_permission("Student Attendance", "create", throw=True)
    frappe.has_permission("Student Attendance", "submit", throw=True)
    if getdate(doc.schedule_date) > getdate(nowdate()):
        frappe.throw("Chưa thể điểm danh buổi học trong tương lai.")
    # Serialize submissions for a session and reject duplicate/stale selections.
    frappe.db.sql("SELECT name FROM `tabCourse Schedule` WHERE name=%s FOR UPDATE", (doc.name,))
    allowed = {r.student: r for r in roster(course_schedule)}
    students = frappe.parse_json(students) if isinstance(students, str) else students
    if not isinstance(students, list) or not students:
        frappe.throw("Chưa chọn học viên để điểm danh.")
    seen = set()
    for row in students:
        student, status = row.get("student"), row.get("status")
        if student in seen or student not in allowed or status not in {"Present", "Absent"}:
            frappe.throw("Danh sách điểm danh không hợp lệ.")
        seen.add(student)
        if allowed[student].status:
            frappe.throw("Học viên đã có điểm danh. Hãy tải lại danh sách; dữ liệu cũ được giữ nguyên.")
        att = frappe.get_doc({"doctype": "Student Attendance", "student": student,
            "student_group": doc.student_group, "course_schedule": doc.name,
            "date": doc.schedule_date, "status": status})
        att.insert()
        att.submit()
    return {"saved": len(seen)}
