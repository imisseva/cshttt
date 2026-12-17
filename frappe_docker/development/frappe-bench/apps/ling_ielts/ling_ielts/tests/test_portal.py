"""Targeted unit tests for Portal assessment result enrichment."""
import unittest
from unittest.mock import patch

import frappe
from ling_ielts.api import portal


class PortalResultsTests(unittest.TestCase):
    def test_empty_results_returns_empty(self):
        self.assertEqual(portal._enrich_assessment_results([]), [])

    def test_enriches_plan_date_examiner_and_sorts_latest_first(self):
        rows = [
            {
                "name": "RES-1",
                "assessment_plan": "ASP-OLD",
                "course": "IELTS Online Test",
                "total_score": 6.0,
                "maximum_score": 9.0,
                "modified": "2026-12-10 10:00:00",
            },
            {
                "name": "RES-2",
                "assessment_plan": "ASP-NEW",
                "course": "IELTS Listening",
                "total_score": 7.0,
                "maximum_score": 9.0,
                "modified": "2026-12-09 10:00:00",
            },
        ]
        plans = [
            {
                "name": "ASP-OLD",
                "assessment_name": "Tuần 1",
                "schedule_date": "2026-12-01",
                "examiner": "INST-1",
                "examiner_name": "Cô Lan",
                "custom_ling_assessment_kind": "Tuần",
            },
            {
                "name": "ASP-NEW",
                "assessment_name": "Cuối tháng 12",
                "schedule_date": "2026-12-15",
                "examiner": "INST-2",
                "examiner_name": "",
                "custom_ling_assessment_kind": "Cuối tháng",
            },
        ]
        instructors = [{"name": "INST-2", "instructor_name": "Thầy Minh"}]

        with patch.object(portal, "_existing_fields", side_effect=lambda _dt, fields: fields), patch.object(
            frappe, "get_all", side_effect=[plans, instructors]
        ):
            enriched = portal._enrich_assessment_results(rows)

        self.assertEqual([r["name"] for r in enriched], ["RES-2", "RES-1"])
        self.assertEqual(enriched[0]["assessment_name"], "Cuối tháng 12")
        self.assertEqual(enriched[0]["schedule_date"], "2026-12-15")
        self.assertEqual(enriched[0]["examiner_name"], "Thầy Minh")
        self.assertEqual(enriched[0]["custom_ling_assessment_kind"], "Cuối tháng")
        self.assertEqual(enriched[1]["examiner_name"], "Cô Lan")

    def test_enriches_transfer_surcharge_payment_status(self):
        transfers = [
            {"name": "LTR-1", "fees_doc": "FEE-UNPAID"},
            {"name": "LTR-2", "fees_doc": "FEE-PAID"},
            {"name": "LTR-3", "fees_doc": None},
        ]
        fees = [
            {"name": "FEE-UNPAID", "outstanding_amount": 6166667.0},
            {"name": "FEE-PAID", "outstanding_amount": 0.0},
        ]
        enriched = portal._enrich_transfer_requests(transfers, fees)
        self.assertEqual(enriched[0]["fee_outstanding"], 6166667.0)
        self.assertFalse(enriched[0]["fee_paid"])
        self.assertEqual(enriched[1]["fee_outstanding"], 0.0)
        self.assertTrue(enriched[1]["fee_paid"])
        self.assertEqual(enriched[2]["fee_outstanding"], 0.0)
        self.assertFalse(enriched[2]["fee_paid"])

    def test_attaches_skill_details_by_result_name(self):
        rows = [{"name": "RES-1", "total_score": 6.5}, {"name": "RES-2", "total_score": 7.0}]
        detail_rows = [
            {"parent": "RES-1", "assessment_criteria": "Listening", "score": 6.5, "maximum_score": 9.0, "idx": 1},
            {"parent": "RES-1", "assessment_criteria": "Reading", "score": 7.0, "maximum_score": 9.0, "idx": 2},
        ]
        with patch.object(frappe, "get_all", return_value=detail_rows):
            out = portal._attach_assessment_skill_details(rows)
        self.assertEqual(len(out[0]["details"]), 2)
        self.assertEqual(out[0]["details"][0]["assessment_criteria"], "Listening")
        self.assertEqual(out[1]["details"], [])


if __name__ == "__main__":
    frappe.init(site="school.localhost")
    frappe.connect()
    try:
        unittest.main()
    finally:
        frappe.destroy()
