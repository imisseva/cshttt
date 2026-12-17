"""Tests for linking IELTS Placement Test levels into Program Enrollment and Student Group."""
import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test import (
    _find_matching_program,
    assign_student_to_group,
    get_placement_enrollment_status,
    get_student_placement_defaults,
    get_suggested_program,
)


class TestPlacementLevelLinking(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.savepoint("placement_level_linking")

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="placement_level_linking")
        super().tearDown()

    def _ensure_program(self, name, upper=None):
        if frappe.db.exists("Program", name):
            return name
        doc = frappe.get_doc(
            {
                "doctype": "Program",
                "program_name": name,
                **({"custom_ielts_upper_band": upper} if upper else {}),
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    def _ensure_academic_year(self, name):
        if frappe.db.exists("Academic Year", name):
            return name
        doc = frappe.get_doc(
            {
                "doctype": "Academic Year",
                "academic_year_name": name,
                "year_start_date": "2026-01-01",
                "year_end_date": "2026-12-31",
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    def _ensure_student(self, email):
        existing = frappe.db.get_value("Student", {"student_email_id": email}, "name")
        if existing:
            return existing
        doc = frappe.get_doc(
            {
                "doctype": "Student",
                "first_name": "_TEST_PT",
                "last_name": "Student",
                "date_of_birth": "2000-01-01",
                "student_email_id": email,
            }
        )
        doc.insert(ignore_permissions=True)
        return doc.name

    def test_program_matching_handles_ranges_and_single_bound(self):
        programs = [
            frappe._dict(name="[DEMO] IELTS 5.0-5.5", program_name="[DEMO] IELTS 5.0-5.5", custom_ielts_upper_band=5.5),
            frappe._dict(name="IELTS 3.0-4.0", program_name="IELTS 3.0-4.0", custom_ielts_upper_band=4.0),
            frappe._dict(name="IELTS 5.0–5.5", program_name="IELTS 5.0–5.5", custom_ielts_upper_band=5.5),
            frappe._dict(name="IELTS 6.0–6.5", program_name="IELTS 6.0–6.5", custom_ielts_upper_band=6.5),
            frappe._dict(name="IELTS 7.0", program_name="IELTS 7.0", custom_ielts_upper_band=8.0),
        ]
        self.assertEqual(_find_matching_program(3.5, programs), "IELTS 3.0-4.0")
        self.assertEqual(_find_matching_program(5.5, programs), "IELTS 5.0–5.5")
        self.assertEqual(_find_matching_program(6.0, programs), "IELTS 6.0–6.5")
        self.assertEqual(_find_matching_program(7.5, programs), "IELTS 7.0")
        self.assertIsNone(_find_matching_program(2.5, programs))

    def test_placement_autofills_enrollment_and_assigns_class(self):
        prog_target = self._ensure_program("_TEST IELTS 6.0–6.5", upper=6.5)
        prog_other = self._ensure_program("_TEST IELTS 5.0–5.5", upper=5.5)
        year = self._ensure_academic_year("_TEST-AY-PT-2026")
        student = self._ensure_student("_test_pt_link@ling-ielts.test")

        test_doc = frappe.get_doc(
            {
                "doctype": "IELTS Placement Test",
                "student": student,
                "test_date": today(),
                "listening": 6.0,
                "reading": 6.0,
                "writing": 6.0,
                "speaking": 6.5,
            }
        )
        test_doc.insert(ignore_permissions=True)
        # Ensure deterministic target program when site has other IELTS 6.0-6.5 programs.
        test_doc.suggested_program = prog_target
        test_doc.save(ignore_permissions=True)

        self.assertEqual(test_doc.overall_band, 6.0)
        self.assertEqual(get_suggested_program(6.0) is not None, True)

        defaults = get_student_placement_defaults(student)
        self.assertEqual(defaults["placement_test"], test_doc.name)
        self.assertEqual(defaults["suggested_program"], prog_target)
        self.assertEqual(defaults["program_enrollment"], "")

        # Program Enrollment inserted without explicit program picks up placement suggested_program.
        enr = frappe.get_doc(
            {
                "doctype": "Program Enrollment",
                "student": student,
                "academic_year": year,
                "enrollment_date": today(),
            }
        )
        enr.insert(ignore_permissions=True)
        self.assertEqual(enr.program, prog_target)

        # Explicit program is preserved and never overwritten.
        enr_explicit = frappe.get_doc(
            {
                "doctype": "Program Enrollment",
                "student": student,
                "program": prog_other,
                "academic_year": year,
                "enrollment_date": today(),
            }
        )
        enr_explicit.insert(ignore_permissions=True)
        self.assertEqual(enr_explicit.program, prog_other)

        group_target = frappe.get_doc(
            {
                "doctype": "Student Group",
                "student_group_name": "_TEST-SG-PT-60",
                "group_based_on": "Batch",
                "program": prog_target,
                "academic_year": year,
            }
        ).insert(ignore_permissions=True)
        group_other = frappe.get_doc(
            {
                "doctype": "Student Group",
                "student_group_name": "_TEST-SG-PT-50",
                "group_based_on": "Batch",
                "program": prog_other,
                "academic_year": year,
            }
        ).insert(ignore_permissions=True)

        status = get_placement_enrollment_status(test_doc.name)
        self.assertEqual(status["program"], prog_target)
        self.assertEqual(status["program_enrollment"]["name"], enr.name)
        group_names = [g["name"] for g in status["student_groups"]]
        self.assertIn(group_target.name, group_names)
        self.assertNotIn(group_other.name, group_names)

        # Mismatched group is rejected.
        with self.assertRaises(frappe.ValidationError):
            assign_student_to_group(test_doc.name, group_other.name)

        # Draft Program Enrollment is rejected until submitted.
        with self.assertRaises(frappe.ValidationError):
            assign_student_to_group(test_doc.name, group_target.name)

        enr.submit()
        defaults_after = get_student_placement_defaults(student)
        self.assertEqual(defaults_after["program_enrollment"], enr.name)
        self.assertEqual(defaults_after["enrolled_program"], prog_target)

        # Unpaid student is still rejected by BR-FEE-03 in Student Group validation.
        with self.assertRaises(frappe.ValidationError):
            assign_student_to_group(test_doc.name, group_target.name)

        # Paid Fees matching program allows assigning student to the class.
        company = frappe.defaults.get_defaults().get("company") or frappe.db.get_value("Company", {}, "name")
        fee_cat = frappe.db.get_value("Fee Category", {}, "name")
        if not fee_cat:
            fee_cat = frappe.get_doc({"doctype": "Fee Category", "category_name": "Học phí"}).insert(
                ignore_permissions=True
            ).name
        fee = frappe.get_doc(
            {
                "doctype": "Fees",
                "student": student,
                "company": company,
                "posting_date": today(),
                "due_date": today(),
                "program_enrollment": enr.name,
                "program": prog_target,
                "academic_year": year,
                "components": [{"fees_category": fee_cat, "amount": 5000000}],
            }
        )
        fee.flags.ignore_mandatory = True
        fee.insert(ignore_permissions=True)
        fee.submit()
        frappe.db.set_value("Fees", fee.name, "outstanding_amount", 0)

        res = assign_student_to_group(test_doc.name, group_target.name)
        self.assertFalse(res["already_joined"])
        group_target.reload()
        self.assertIn(student, [r.student for r in group_target.students])

        # Idempotent second call.
        res2 = assign_student_to_group(test_doc.name, group_target.name)
        self.assertTrue(res2["already_joined"])

    def test_permissions_enforced_on_placement_linking_apis(self):
        teacher_email = "_test_pt_teacher@ling-ielts.test"
        if not frappe.db.exists("User", teacher_email):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": teacher_email,
                    "first_name": "PT Teacher",
                    "enabled": 1,
                    "send_welcome_email": 0,
                    "roles": [{"role": "Instructor"}],
                }
            ).insert(ignore_permissions=True)

        student = self._ensure_student("_test_pt_perm_stu@ling-ielts.test")
        prog = self._ensure_program("_TEST IELTS 5.0–5.5", upper=5.5)
        year = self._ensure_academic_year("_TEST-AY-PT-2026")
        test_doc = frappe.get_doc(
            {
                "doctype": "IELTS Placement Test",
                "student": student,
                "test_date": today(),
                "listening": 5.0,
                "reading": 5.5,
                "writing": 5.5,
                "speaking": 5.5,
            }
        ).insert(ignore_permissions=True)
        group = frappe.get_doc(
            {
                "doctype": "Student Group",
                "student_group_name": "_TEST-SG-PT-PERM",
                "group_based_on": "Batch",
                "program": prog,
                "academic_year": year,
            }
        ).insert(ignore_permissions=True)

        frappe.set_user(teacher_email)
        with self.assertRaises(frappe.PermissionError):
            get_student_placement_defaults(student)
        with self.assertRaises(frappe.PermissionError):
            assign_student_to_group(test_doc.name, group.name)
