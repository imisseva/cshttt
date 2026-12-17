"""Unit & savepoint integration tests for 4-skill IELTS Assessment Plan / Result."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from ling_ielts import ling_assessment


class Assessment4SkillsUnitTests(unittest.TestCase):
    def test_4_skills_plan_allows_9_per_skill_with_total_9(self):
        plan = ling_assessment.LingAssessmentPlan.__new__(ling_assessment.LingAssessmentPlan)
        plan.custom_is_ielts_4_skills = 1
        plan.maximum_assessment_score = 36
        plan.assessment_criteria = [
            SimpleNamespace(assessment_criteria=skill, maximum_score=9)
            for skill in ling_assessment.IELTS_4_SKILLS
        ]
        plan.validate_max_score()
        self.assertEqual(plan.maximum_assessment_score, 9)

    def test_4_skills_plan_rejects_incomplete_skills(self):
        plan = ling_assessment.LingAssessmentPlan.__new__(ling_assessment.LingAssessmentPlan)
        plan.custom_is_ielts_4_skills = 1
        plan.maximum_assessment_score = 9
        plan.assessment_criteria = [
            SimpleNamespace(assessment_criteria="Listening", maximum_score=9),
            SimpleNamespace(assessment_criteria="Reading", maximum_score=9),
        ]
        with self.assertRaises(frappe.ValidationError):
            plan.validate_max_score()

    def test_4_skills_result_computes_ielts_rounded_band(self):
        cases = [
            ((6.5, 6.5, 6.0, 6.0), 6.5),   # 6.25 -> 6.5
            ((6.0, 6.5, 6.0, 6.0), 6.0),   # 6.125 -> 6.0
            ((7.0, 7.0, 6.5, 6.5), 7.0),   # 6.75 -> 7.0
            ((0.0, 0.0, 0.0, 0.0), 0.0),   # zero score allowed
        ]
        for (l, r, w, s), expected in cases:
            res = ling_assessment.LingAssessmentResult.__new__(ling_assessment.LingAssessmentResult)
            res.assessment_plan = "ASP-4SKILL"
            res.grading_scale = "Ling IELTS Default"
            res.details = [
                SimpleNamespace(assessment_criteria="Listening", score=l, maximum_score=9, grade=None),
                SimpleNamespace(assessment_criteria="Reading", score=r, maximum_score=9, grade=None),
                SimpleNamespace(assessment_criteria="Writing", score=w, maximum_score=9, grade=None),
                SimpleNamespace(assessment_criteria="Speaking", score=s, maximum_score=9, grade=None),
            ]
            with patch.object(ling_assessment, "is_ielts_4_skills_plan", return_value=True), patch.object(
                ling_assessment, "get_grade", return_value="-"
            ):
                res.validate_grade()
            self.assertEqual(res.maximum_score, 9.0)
            self.assertEqual(res.total_score, expected)

    def test_4_skills_result_rejects_out_of_range_score(self):
        res = ling_assessment.LingAssessmentResult.__new__(ling_assessment.LingAssessmentResult)
        res.assessment_plan = "ASP-4SKILL"
        res.details = [
            SimpleNamespace(assessment_criteria="Listening", score=9.5, maximum_score=9),
            SimpleNamespace(assessment_criteria="Reading", score=7.0, maximum_score=9),
            SimpleNamespace(assessment_criteria="Writing", score=6.0, maximum_score=9),
            SimpleNamespace(assessment_criteria="Speaking", score=6.5, maximum_score=9),
        ]
        with self.assertRaises(frappe.ValidationError):
            res._validate_ielts_4_skills_details()

    def test_4_skills_plan_allows_empty_course_while_standard_requires_course(self):
        plan = ling_assessment.LingAssessmentPlan.__new__(ling_assessment.LingAssessmentPlan)
        plan.custom_is_ielts_4_skills = 0
        plan.course = None
        with self.assertRaises(frappe.ValidationError):
            plan.validate()

        plan4 = ling_assessment.LingAssessmentPlan.__new__(ling_assessment.LingAssessmentPlan)
        plan4.custom_is_ielts_4_skills = 1
        plan4.course = None
        with patch.object(ling_assessment.AssessmentPlan, "validate") as super_validate:
            plan4.validate()
        super_validate.assert_called_once()

    def test_submit_notification_sends_band_and_skill_breakdown(self):
        doc = frappe._dict(
            name="EDU-RES-2026-00001",
            student="HV-001",
            student_group="IELTS-5.0",
            course="IELTS General",
            assessment_plan="ASP-4SKILL",
            total_score=6.5,
            maximum_score=9.0,
            details=[
                frappe._dict(assessment_criteria="Listening", score=6.5),
                frappe._dict(assessment_criteria="Reading", score=7.0),
                frappe._dict(assessment_criteria="Writing", score=6.0),
                frappe._dict(assessment_criteria="Speaking", score=6.5),
            ],
        )
        with patch("ling_ielts.vnpay._get_fee_recipient_emails", return_value=["hv@example.test"]), patch(
            "ling_ielts.ling_online._create_in_app_notifications"
        ) as notify_mock, patch.object(
            frappe.db,
            "get_value",
            return_value={
                "assessment_name": "Kiểm tra tháng 12",
                "custom_ling_assessment_kind": "Cuối tháng",
                "custom_is_ielts_4_skills": 1,
            },
        ):
            ling_assessment.notify_assessment_result_submitted(doc)

        notify_mock.assert_called_once()
        recipients, subject, description, doctype, docname = notify_mock.call_args.args
        self.assertEqual(recipients, ["hv@example.test"])
        self.assertIn("Overall Band 6.5", subject)
        self.assertIn("Listening: 6.5", description)
        self.assertIn("Speaking: 6.5", description)
        self.assertEqual(doctype, "Assessment Result")
        self.assertEqual(docname, "EDU-RES-2026-00001")


if __name__ == "__main__":
    frappe.init(site="school.localhost")
    frappe.connect()
    bench_path = frappe.utils.get_bench_path()
    edu_parent = os.path.join(bench_path, "apps", "education")
    if edu_parent not in sys.path:
        sys.path.insert(0, edu_parent)
    try:
        unittest.main()
    finally:
        frappe.destroy()
