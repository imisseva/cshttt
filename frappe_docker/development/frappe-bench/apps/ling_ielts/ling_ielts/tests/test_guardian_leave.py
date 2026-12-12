"""Real guardian creation tests. Every fixture and leave is rolled back."""
import unittest
import frappe
from frappe.utils import add_days, nowdate
from ling_ielts.api.portal import submit_student_leave, get_portal_bootstrap


class GuardianLeaveTests(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.savepoint("guardian_leave_test")
        self.user = "guardian.leave.test@ling-ielts.test"
        frappe.get_doc({"doctype": "User", "email": self.user, "first_name": "Guardian leave test",
            "send_welcome_email": 0, "user_type": "Website User", "roles": [{"role": "Guardian"}]}).insert(ignore_permissions=True)
        self.guardian = frappe.get_doc({"doctype": "Guardian", "guardian_name": "Guardian leave test",
            "user": self.user, "email_address": self.user}).insert(ignore_permissions=True)
        self.student = frappe.db.get_value("Student", {"user": "demo.hocviena@ling-ielts.test"}, "name")
        student = frappe.get_doc("Student", self.student)
        student.append("guardians", {"guardian": self.guardian.name, "guardian_name": self.guardian.guardian_name})
        student.save(ignore_permissions=True)
        groups = frappe.get_all("Student Group Student", filters={"student": self.student, "active": 1}, pluck="parent")
        schedules = frappe.get_all("Course Schedule", filters={"student_group": ["in", groups],
            "schedule_date": [">=", add_days(nowdate(), 1)], "docstatus": ["!=", 2]},
            fields=["name", "schedule_date", "custom_session_status"], order_by="schedule_date asc", limit_page_length=100)
        self.schedule = next((s.name for s in schedules if s.custom_session_status != "Nghỉ - chờ bù" and not frappe.db.exists(
            "Student Leave Application", {"student": self.student, "course_schedule": s.name, "docstatus": ["!=", 2]})), None)
        self.assertTrue(self.schedule, "Need an upcoming session without a leave request")
        self.other = frappe.db.get_value("Student", {"name": ["!=", self.student]}, "name")
        frappe.set_user(self.user)

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="guardian_leave_test")
        frappe.clear_cache(user=self.user)
        frappe.clear_messages()

    def test_guardian_can_open_blank_leave_form(self):
        self.assertTrue(frappe.has_permission("Student Leave Application", "create"))

    def test_portal_creates_pending_leave_for_linked_child(self):
        self.assertIn(self.student, [s.name for s in get_portal_bootstrap()["students"]])
        result = submit_student_leave(self.student, self.schedule, "Kiểm thử phụ huynh xin nghỉ cho con")
        doc = frappe.get_doc("Student Leave Application", result["name"])
        self.assertEqual(doc.student, self.student)
        self.assertEqual(doc.owner, self.user)
        self.assertEqual(doc.docstatus, 0)
        self.assertEqual(doc.custom_leave_status, "Chờ duyệt")
        self.assertIn(doc.name, frappe.get_list(doc.doctype, pluck="name"))

    def test_guardian_cannot_create_for_unlinked_student(self):
        with self.assertRaises(frappe.PermissionError):
            submit_student_leave(self.other, self.schedule, "Not my child")

    def test_guardian_cannot_approve_own_request(self):
        result = submit_student_leave(self.student, self.schedule, "Kiểm thử")
        doc = frappe.get_doc("Student Leave Application", result["name"])
        self.assertFalse(frappe.has_permission(doc.doctype, "submit", doc=doc))
        doc.custom_leave_status = "Chấp thuận"
        with self.assertRaises(frappe.PermissionError):
            doc.save()

    def test_email_link_without_user_is_supported(self):
        frappe.set_user("Administrator")
        self.guardian.db_set("user", None)
        frappe.set_user(self.user)
        result = submit_student_leave(self.student, self.schedule, "Kiểm thử liên kết email")
        self.assertEqual(result["custom_leave_status"], "Chờ duyệt")


def run():
    result = unittest.TestResult()
    unittest.defaultTestLoader.loadTestsFromTestCase(GuardianLeaveTests).run(result)
    if not result.wasSuccessful():
        raise AssertionError(str(result.errors + result.failures))
    return {"passed": result.testsRun, "data": "rolled back"}
