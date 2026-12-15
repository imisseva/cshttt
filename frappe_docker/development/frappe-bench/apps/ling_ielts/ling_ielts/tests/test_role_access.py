"""Persona boundary tests on real Frappe records; all fixture changes roll back."""
import unittest
from unittest.mock import patch
from werkzeug.exceptions import HTTPException
from types import SimpleNamespace

import frappe

from ling_ielts import role_access, role_ui
from ling_ielts.api.dashboard import get_overview

TEACHER = "demo.giaoviena@ling-ielts.test"
OTHER = "demo.giaovienb@ling-ielts.test"
STUDENT = "demo.hocviena@ling-ielts.test"
MANAGER = "demo.quanly@ling-ielts.test"


class RoleAccessTests(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.savepoint("role_access_test")
        self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
        self.other_student = frappe.db.get_value("Student", {"name": ["!=", self.student]}, "name")
        self.other_instructor = frappe.db.get_value("Instructor", {"custom_email": OTHER}, "name")
        self.programs = frappe.get_all("Program", pluck="name", order_by="creation asc", limit=2)

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="role_access_test")
        frappe.clear_messages()
        frappe.clear_cache(user=TEACHER)
        frappe.clear_cache(user="rbac.guardian.test@ling-ielts.test")
        frappe.clear_cache(user="rbac.assignment.test@ling-ielts.test")

    def test_teacher_roles_are_narrow_and_cannot_administer_users(self):
        frappe.set_user(TEACHER)
        self.assertNotIn("Academics User", frappe.get_roles())
        self.assertFalse(frappe.has_permission("User", "create"))
        self.assertFalse(frappe.has_permission("User", "write", doc=MANAGER))
        self.assertFalse(frappe.has_permission("Role Profile", "write"))
        self.assertEqual(frappe.get_list("User", pluck="name"), [TEACHER])

    def test_teacher_cannot_read_other_user_or_change_own_role_profile(self):
        frappe.set_user(TEACHER)
        self.assertFalse(frappe.has_permission("User", "read", doc=OTHER))
        user = frappe.get_doc("User", TEACHER)
        user.role_profile_name = "Ling IELTS - Quản lý"
        try:
            user.save()
        except frappe.PermissionError:
            pass
        # Native permlevel filtering may discard a forbidden field before validation.
        reloaded = frappe.get_doc("User", TEACHER)
        self.assertNotIn("Education Manager", [row.role for row in reloaded.roles])
        self.assertNotIn("Ling IELTS - Quản lý", [row.role_profile for row in reloaded.role_profiles])

    def test_teacher_can_change_personal_name(self):
        frappe.set_user(TEACHER)
        user = frappe.get_doc("User", TEACHER)
        user.first_name = "Temporary personal-name check"
        user.save()
        self.assertEqual(frappe.db.get_value("User", TEACHER, "first_name"), "Temporary personal-name check")

    def test_teacher_business_write_matrix(self):
        frappe.set_user(TEACHER)
        for doctype in ["User", "Student", "Student Group", "Program", "Course", "Course Schedule", "Fees", "Fee Structure", "Payment Entry"]:
            self.assertFalse(frappe.has_permission(doctype, "create"), doctype)
        for doctype in ["Instructor Availability", "Instructor Reschedule Request", "Level Transfer Request", "Student Attendance", "Assessment Result"]:
            self.assertTrue(frappe.has_permission(doctype, "create"), doctype)
        self.assertTrue(frappe.has_permission("Student Leave Application", "read"))

    def test_teacher_queries_and_documents_exclude_unassigned_student(self):
        # Another student can already belong to one of the demo teacher's classes.
        instructors = frappe.get_all("Instructor", filters={"custom_email": TEACHER}, pluck="name")
        groups = frappe.get_all("Student Group Instructor", filters={"instructor": ["in", instructors]}, pluck="parent")
        enrolled = frappe.get_all("Student Group Student", filters={"active": 1, "parent": ["in", groups]}, pluck="student")
        unassigned = frappe.db.get_value("Student", {"name": ["not in", enrolled + [self.student]]}, "name")
        self.assertTrue(unassigned, "The test needs a student outside the teacher's classes")
        frappe.set_user(TEACHER)
        self.assertNotIn(unassigned, frappe.get_list("Student", pluck="name"))
        self.assertFalse(frappe.has_permission("Student", "read", doc=unassigned))
        self.assertTrue(frappe.has_permission("Student", "read", doc=self.student))

    def test_teacher_cannot_edit_other_instructor_availability(self):
        name = frappe.db.get_value("Instructor Availability", {"instructor": self.other_instructor}, "name")
        self.assertTrue(name)
        frappe.set_user(TEACHER)
        self.assertFalse(frappe.has_permission("Instructor Availability", "write", doc=name))
        self.assertNotIn(name, frappe.get_list("Instructor Availability", pluck="name", limit=500))
        forged = frappe.get_doc({"doctype": "Instructor Availability", "instructor": self.other_instructor})
        with self.assertRaises(frappe.PermissionError):
            role_access.validate_actor_changes(forged)

    def test_teacher_cannot_approve_own_reschedule_request(self):
        own = frappe.db.get_value("Instructor", {"custom_email": TEACHER}, "name")
        schedule = frappe.db.get_value("Course Schedule", {"instructor": own}, "name")
        frappe.set_user(TEACHER)
        request = frappe.get_doc({"doctype": "Instructor Reschedule Request", "instructor": own,
                                  "course_schedule": schedule, "status": "Chấp thuận"})
        with self.assertRaises(frappe.PermissionError):
            role_access.validate_actor_changes(request)
        self.assertFalse(frappe.has_permission("Instructor Reschedule Request", "submit"))

    def test_assigned_placement_grader_can_grade_pre_enrollment_student(self):
        instructor = frappe.db.get_value("Instructor", {"custom_email": TEACHER}, "name")
        test = frappe.get_doc({"doctype": "IELTS Placement Test", "student": self.other_student,
                               "giáo_viên_chấm": instructor, "listening": 6, "reading": 6, "writing": 6, "speaking": 6})
        # This permission fixture only needs the assignment anchors, not a completed exam.
        test.insert(ignore_permissions=True, ignore_mandatory=True)
        frappe.set_user(TEACHER)
        self.assertTrue(frappe.has_permission(test.doctype, "write", doc=test.name))
        role_access.validate_actor_changes(test)
        test.student = self.student
        with self.assertRaises(frappe.PermissionError):
            role_access.validate_actor_changes(test)

    def test_student_only_sees_own_records(self):
        frappe.set_user(STUDENT)
        self.assertEqual(frappe.get_list("Student", pluck="name"), [self.student])
        self.assertFalse(frappe.has_permission("Student", "read", doc=self.other_student))
        self.assertEqual(frappe.get_list("User", pluck="name"), [STUDENT])
        for doctype in ["Fees", "Assessment Result", "Student Attendance", "Program Enrollment"]:
            for row in frappe.get_list(doctype, fields=["name", "student"], limit=500):
                self.assertEqual(row.student, self.student)

    def test_student_class_payload_hides_entire_roster(self):
        frappe.set_user(STUDENT)
        groups = frappe.get_list("Student Group", pluck="name")
        self.assertTrue(groups)
        frappe.set_user("Administrator")
        self.assertTrue(frappe.get_doc("Student Group", groups[0]).students)
        frappe.set_user(STUDENT)
        from frappe.client import get
        payload = get("Student Group", groups[0])
        self.assertFalse(payload.get("students"))  # native serialization retains a redacted table as []

    def test_manager_can_assign_app_role_profile(self):
        email = "rbac.assignment.test@ling-ielts.test"
        frappe.get_doc({"doctype": "User", "email": email, "first_name": "RBAC assignment test", "send_welcome_email": 0,
                        "user_type": "System User", "roles": [{"role": "Student"}]}).insert(ignore_permissions=True)
        frappe.set_user(MANAGER)
        user = frappe.get_doc("User", email)
        user.append("role_profiles", {"role_profile": "Ling IELTS - Giáo viên"})
        user.save()
        reloaded = frappe.get_doc("User", email)
        self.assertIn("Instructor", [row.role for row in reloaded.roles])
        self.assertNotIn("System Manager", [row.role for row in reloaded.roles])

    def test_student_cannot_create_finance_grade_or_approval_records(self):
        frappe.set_user(STUDENT)
        for doctype in ["User", "Payment Entry", "Fees", "Student Attendance", "Assessment Result", "Course Schedule", "Level Transfer Request"]:
            self.assertFalse(frappe.has_permission(doctype, "create"), doctype)
        self.assertTrue(frappe.has_permission("Student Leave Application", "create"))

    def test_student_cannot_modify_transfer_financial_fields(self):
        original = frappe.get_doc({"doctype": "Level Transfer Request", "student": self.student, "status": "Chờ duyệt",
            "current_program": self.programs[0], "new_program": self.programs[1],
            "total_sessions": 24, "remaining_sessions": 12, "current_fee": 100, "new_fee": 200})
        original.insert(ignore_permissions=True)
        frappe.set_user(STUDENT)
        original.new_fee = 1
        original.status = "Học viên đồng ý"
        with self.assertRaises(frappe.PermissionError):
            role_access.validate_actor_changes(original)

    def test_student_can_respond_to_pending_transfer(self):
        doc = frappe.get_doc({"doctype": "Level Transfer Request", "student": self.student, "status": "Chờ duyệt",
            "current_program": self.programs[0], "new_program": self.programs[1],
            "total_sessions": 24, "remaining_sessions": 12, "current_fee": 100, "new_fee": 200})
        doc.insert(ignore_permissions=True)
        frappe.set_user(STUDENT)
        doc = frappe.get_doc(doc.doctype, doc.name)
        doc.status = "Học viên đồng ý"
        doc.save()
        self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "status"), "Học viên đồng ý")

    def test_manager_can_manage_users_but_not_grant_system_manager(self):
        frappe.set_user(MANAGER)
        self.assertTrue(frappe.has_permission("User", "create"))
        self.assertTrue(frappe.has_permission("User", "write", doc=TEACHER))
        self.assertFalse(frappe.has_permission("Role Profile", "write"))
        self.assertFalse(frappe.has_permission("Role Profile", "create"))
        doc = frappe.get_doc({"doctype": "Role Profile", "role_profile": "Temporary privilege escalation",
                              "roles": [{"role": "System Manager"}]})
        with self.assertRaises(frappe.PermissionError):
            role_access.validate_actor_changes(doc)

    def check_landing(self, portal):
        target = "/ling-portal" if portal else "/desk/ling-ielts/ling-overview"
        request = SimpleNamespace(method="POST", path="/api/method/login")
        response = frappe._dict(message="Logged In", redirect_to="/desk/student")
        with patch.object(role_ui, "frappe", SimpleNamespace(
            local=SimpleNamespace(request=request, response=response),
            session=frappe.session, form_dict={}, get_roles=frappe.get_roles,
        )):
            role_ui.route_login()
            self.assertEqual((response.home_page, response.redirect_to), (target, target))
            request.method = "GET"
            for path in ("/", "/desk/student" if portal else "/ling-portal"):
                request.path = path
                with self.assertRaises(HTTPException) as caught:
                    role_ui.route_login()
                self.assertEqual(caught.exception.response.location, target)
            for path in (target, "/api/method/ping", "/learning-resources", "/assets/app.js"):
                request.path = path
                role_ui.route_login()

    def test_login_target_by_role(self):
        for user in (STUDENT, TEACHER, MANAGER, "Administrator"):
            frappe.set_user(user)
            self.check_landing(user == STUDENT)

    def test_guardian_only_sees_linked_child(self):
        email = "rbac.guardian.test@ling-ielts.test"
        frappe.get_doc({"doctype": "User", "email": email, "first_name": "RBAC guardian test", "send_welcome_email": 0,
                        "user_type": "System User", "roles": [{"role": "Guardian"}]}).insert(ignore_permissions=True)
        guardian = frappe.get_doc({"doctype": "Guardian", "guardian_name": "RBAC guardian test", "user": email}).insert(ignore_permissions=True)
        student = frappe.get_doc("Student", self.student)
        student.append("guardians", {"guardian": guardian.name, "guardian_name": guardian.guardian_name})
        student.save(ignore_permissions=True)
        frappe.set_user(email)
        self.assertEqual(role_access.persona(), "guardian")
        self.check_landing(True)
        self.assertEqual(frappe.get_list("Student", pluck="name"), [self.student])
        self.assertFalse(frappe.has_permission("Student", "read", doc=self.other_student))
        self.assertEqual(get_overview("2026-12-09")["access"]["persona"], "guardian")
        self.assertFalse(frappe.has_permission("User", "create"))
        self.assertFalse(frappe.has_permission("Student Attendance", "write"))

    def test_sidebar_and_dashboard_are_distinct_by_role(self):
        source = {"app": "ling_ielts", "items": [{"type": "Section Break", "label": "Admin"},
            {"type": "Link", "link_type": "DocType", "link_to": "User"},
            {"type": "Section Break", "label": "Academic"},
            {"type": "Link", "link_type": "DocType", "link_to": "Student Attendance Tool"}]}
        import copy
        for user, kind in [(TEACHER, "teacher"), (STUDENT, "student"), (MANAGER, "manager")]:
            frappe.set_user(user)
            routes = {"Student Attendance Tool": "Education", "Course": "Education", "User": "Core"}
            boot = frappe._dict(module_sidebars={"Ling Ielts": copy.deepcopy(source)},
                                canonical_shell={"DocType": routes})
            role_ui.boot_session(boot)
            links = [row.get("link_to") for row in boot.module_sidebars["Ling Ielts"]["items"]]
            urls = {row.get("url") for row in boot.module_sidebars["Ling Ielts"]["items"] if row.get("url")}
            self.assertEqual("User" in links, kind == "manager")
            self.assertNotIn("/learning-plans", urls)
            self.assertNotIn("/monthly-progress", urls)
            self.assertEqual(routes["Student Attendance Tool"],
                             "Ling Ielts" if kind in ("teacher", "manager") and "Student Attendance Tool" in links else "Education")
            self.assertEqual(routes["Course"], "Education")
            self.assertEqual(routes["User"], "Core")
            self.assertEqual(boot.ling_access["persona"], kind)
            data = get_overview("2026-12-09")
            self.assertEqual(data["access"]["persona"], kind)
            if kind != "manager":
                self.assertNotIn("User", [i["doctype"] for g in data["navigation"] for i in g["items"]])

    def test_attendance_tool_denies_unassigned_class(self):
        frappe.set_user(TEACHER)
        own = frappe.get_list("Student Group", pluck="name")
        frappe.set_user("Administrator")
        foreign = frappe.db.get_value("Student Group", {"name": ["not in", own]}, "name")
        self.assertTrue(foreign)
        frappe.set_user(TEACHER)
        with self.assertRaises(frappe.PermissionError):
            role_access.attendance_records("Student Group", "2026-12-09", foreign)


if __name__ == "__main__":
    frappe.init(site="school.localhost")
    frappe.connect()
    try:
        unittest.main(verbosity=2)
    finally:
        frappe.db.rollback()
        frappe.destroy()
