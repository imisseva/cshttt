"""Targeted permission regression checks; no business fixtures are changed."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import frappe
from ling_ielts import localization, role_access
from ling_ielts.api import attendance


class TeachingUiTests(unittest.TestCase):
    def test_teacher_can_open_blank_plan_but_cannot_save_without_assigned_class(self):
        doc = SimpleNamespace(doctype="Assessment Plan", student_group=None, is_new=lambda: True)
        with patch.object(role_access, "persona", return_value="teacher"), patch.object(role_access, "in_scope", return_value=False):
            self.assertTrue(role_access.has_permission(doc, user="teacher@example.test", ptype="create"))
            self.assertFalse(role_access.new_scope(doc, "teacher@example.test"))

    def test_teacher_cannot_save_plan_for_another_class(self):
        doc = SimpleNamespace(doctype="Assessment Plan", student_group="other", is_new=lambda: True)
        with patch.object(role_access, "persona", return_value="teacher"), patch.object(role_access, "in_scope", return_value=False):
            self.assertFalse(role_access.has_permission(doc, user="teacher@example.test", ptype="create"))

    def test_learner_cannot_use_attendance_api(self):
        with patch.object(attendance, "persona", return_value="student"):
            with self.assertRaises(frappe.PermissionError):
                attendance.classes()

    def test_future_attendance_cannot_be_saved(self):
        with patch.object(attendance, "check_schedule", return_value=SimpleNamespace(schedule_date="2099-01-01")), patch.object(frappe, "has_permission", return_value=True):
            with self.assertRaises(frappe.ValidationError):
                attendance.save("session", [])

    def test_teacher_without_linked_instructor_has_no_sessions(self):
        with patch.object(attendance, "check_actor"), patch.object(attendance, "persona", return_value="teacher"), patch.object(frappe.db, "sql", return_value=[]):
            self.assertEqual(attendance.classes(), [])

    def test_assessment_plan_and_result_autofill_hidden_grading_scale(self):
        plan = frappe._dict(doctype="Assessment Plan", grading_scale=None)
        with patch.object(localization, "ensure_default_grading_scale", return_value="Ling IELTS Default"):
            localization.ensure_assessment_grading_scale(plan)
        self.assertEqual(plan.grading_scale, "Ling IELTS Default")

        result = frappe._dict(doctype="Assessment Result", assessment_plan="ASP-1", grading_scale=None)
        with patch.object(frappe.db, "get_value", return_value="Custom Scale") as get_val:
            localization.ensure_assessment_grading_scale(result)
        get_val.assert_called_once_with("Assessment Plan", "ASP-1", "grading_scale")
        self.assertEqual(result.grading_scale, "Custom Scale")

        kept = frappe._dict(doctype="Assessment Plan", grading_scale="Explicit Scale")
        with patch.object(localization, "ensure_default_grading_scale") as fallback:
            localization.ensure_assessment_grading_scale(kept)
        fallback.assert_not_called()
        self.assertEqual(kept.grading_scale, "Explicit Scale")


def run():
    result = unittest.TestResult()
    unittest.defaultTestLoader.loadTestsFromTestCase(TeachingUiTests).run(result)
    if not result.wasSuccessful():
        raise AssertionError(str(result.errors + result.failures))
    return {"passed": result.testsRun}


def site_checks():
    """Read-only checks using installed metadata and actual linked accounts."""
    original = frappe.session.user
    try:
        frappe.set_user("Administrator")
        meta = frappe.get_meta("Assessment Plan")
        assert not meta.in_create and not meta.read_only
        from ling_ielts.ling_fees import check_group_fees
        students = frappe.get_all("Student", pluck="name", limit=1)
        if students:
            assert check_group_fees(students)[0]["student_name"]
        checked = 0
        for instructor in frappe.get_all("Instructor", fields=["name", "custom_email"]):
            user = instructor.custom_email
            if not user or not frappe.db.exists("User", user) or role_access.persona(user) != "teacher":
                continue
            frappe.set_user(user)
            assert frappe.has_permission("Assessment Plan", "create")
            schedules = frappe.get_list("Course Schedule", filters={"instructor": instructor.name}, fields=["schedule_date"], limit_page_length=1)
            if schedules:
                rows = attendance.classes(schedules[0].schedule_date)
                for row in rows:
                    assert frappe.db.get_value("Course Schedule", row.name, "instructor") == instructor.name
                    attendance.roster(row.name)
            checked += 1
            frappe.set_user("Administrator")
        assert checked, "No linked teacher accounts to verify"
        return {"metadata": "pass", "fee_student_names": "pass", "teacher_accounts_checked": checked}
    finally:
        frappe.set_user(original)


def attendance_roundtrip():
    """Insert/submit then rollback a real attendance; verify repeat protection."""
    original = frappe.session.user
    frappe.set_user("Administrator")
    frappe.db.savepoint("teaching_ui_roundtrip")
    try:
        schedules = frappe.get_all("Course Schedule", filters={"schedule_date": ["<=", frappe.utils.nowdate()],
            "docstatus": ["!=", 2]}, fields=["name", "custom_session_status"], order_by="schedule_date desc", limit_page_length=100)
        for session in schedules:
            if session.custom_session_status == "Nghỉ - chờ bù":
                continue
            rows = attendance.roster(session.name)
            unmarked = [row for row in rows if not row.status]
            if not unmarked:
                continue
            payload = [{"student": unmarked[0].student, "status": "Present"}]
            assert attendance.save(session.name, payload)["saved"] == 1
            assert any(row.student == unmarked[0].student and row.status == "Present" for row in attendance.roster(session.name))
            try:
                attendance.save(session.name, payload)
            except frappe.ValidationError:
                return {"insert_submit": "pass", "repeat_protection": "pass", "test_data": "rolled_back"}
            raise AssertionError("Duplicate attendance was allowed")
        raise AssertionError("No available session for rollback test")
    finally:
        frappe.db.rollback(save_point="teaching_ui_roundtrip")
        frappe.set_user(original)


def attendance_roundtrip_with_demo_calendar():
    """Exercise persistence with an explicit test calendar, without setting company defaults."""
    calendar = frappe.db.get_value("Holiday List", {"name": "[DEMO] Lịch demo"}, "name")
    assert calendar
    with patch("education.education.doctype.student_attendance.student_attendance.get_holiday_list", return_value=calendar):
        result = attendance_roundtrip()
    result["calendar"] = "test-only override; company configuration unchanged"
    return result
