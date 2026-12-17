"""Tests for Instructor account creation endpoint; all changes roll back."""
import unittest

import frappe
from frappe.utils.password import check_password

from ling_ielts.api.instructor import DEFAULT_TEACHER_PASSWORD, TEACHER_ROLE_PROFILE, create_account

MANAGER = "test.instructor.manager@ling-ielts.test"
TEACHER = "test.instructor.teacher@ling-ielts.test"
NEW_TEACHER = "new.teacher.test@ling-ielts.test"


class InstructorAccountTests(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("instructor_account_test")
		self._ensure_user(MANAGER, "Ling IELTS - Quản lý", ["Education Manager"])
		self._ensure_user(TEACHER, TEACHER_ROLE_PROFILE, ["Instructor"])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="instructor_account_test")
		frappe.clear_messages()
		for user in (MANAGER, TEACHER, NEW_TEACHER):
			frappe.clear_cache(user=user)

	def _ensure_user(self, email, role_profile, fallback_roles):
		if frappe.db.exists("User", email):
			return
		payload = {
			"doctype": "User",
			"email": email,
			"first_name": email.split("@")[0],
			"enabled": 1,
			"user_type": "System User",
			"send_welcome_email": 0,
		}
		if frappe.db.exists("Role Profile", role_profile):
			payload["role_profiles"] = [{"role_profile": role_profile}]
		else:
			payload["roles"] = [{"role": role} for role in fallback_roles]
		frappe.get_doc(payload).insert(ignore_permissions=True)

	def _make_instructor(self, name, custom_email=None):
		doc = frappe.get_doc(
			{
				"doctype": "Instructor",
				"instructor_name": name,
				"status": "Active",
				"custom_email": custom_email,
			}
		)
		doc.insert(ignore_permissions=True)
		return doc

	def test_manager_can_create_teacher_account_with_default_password(self):
		instructor = self._make_instructor("[TEST] Giáo viên Mới")

		frappe.set_user(MANAGER)
		result = create_account(instructor.name, email=NEW_TEACHER)

		self.assertEqual(result["user"], NEW_TEACHER)
		self.assertEqual(result["default_password"], DEFAULT_TEACHER_PASSWORD)
		self.assertEqual(result["role_profile"], TEACHER_ROLE_PROFILE)

		user = frappe.get_doc("User", NEW_TEACHER)
		self.assertEqual(user.enabled, 1)
		self.assertEqual(user.user_type, "System User")
		self.assertIn(TEACHER_ROLE_PROFILE, [row.role_profile for row in user.role_profiles])
		self.assertIn("Instructor", [row.role for row in user.roles])
		self.assertNotIn("System Manager", [row.role for row in user.roles])
		check_password(NEW_TEACHER, DEFAULT_TEACHER_PASSWORD)

		instructor.reload()
		self.assertEqual(instructor.custom_email, NEW_TEACHER)

	def test_rejects_non_manager(self):
		instructor = self._make_instructor("[TEST] Giáo viên Bị Chặn", "blocked.teacher@ling-ielts.test")
		frappe.set_user(TEACHER)
		with self.assertRaises(frappe.PermissionError):
			create_account(instructor.name)

	def test_rejects_missing_email_and_existing_user(self):
		no_email = self._make_instructor("[TEST] Không Email")
		existing = self._make_instructor("[TEST] Trùng User", TEACHER)

		frappe.set_user(MANAGER)
		with self.assertRaises(frappe.ValidationError):
			create_account(no_email.name)
		with self.assertRaises(frappe.ValidationError):
			create_account(existing.name)

	def test_rejects_duplicate_instructor_email(self):
		self._make_instructor("[TEST] Giáo viên 1", "dup.teacher@ling-ielts.test")
		second = self._make_instructor("[TEST] Giáo viên 2")

		frappe.set_user(MANAGER)
		with self.assertRaises(frappe.ValidationError):
			create_account(second.name, email="dup.teacher@ling-ielts.test")


def run():
	result = unittest.TestResult()
	unittest.defaultTestLoader.loadTestsFromTestCase(InstructorAccountTests).run(result)
	if not result.wasSuccessful():
		raise AssertionError(str(result.errors + result.failures))
	return {"passed": result.testsRun}


if __name__ == "__main__":
	frappe.init(site="school.localhost")
	frappe.connect()
	try:
		print(run())
	finally:
		frappe.destroy()
