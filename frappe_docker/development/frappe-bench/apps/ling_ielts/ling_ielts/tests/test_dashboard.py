"""Read-only dashboard integration and permission tests; no business writes."""
import unittest
from unittest.mock import patch

import frappe

from ling_ielts.api import dashboard


class DashboardTests(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.clear_messages()

    def test_guest_cannot_open_overview(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.AuthenticationError):
            dashboard.get_overview()

    def test_invalid_date_is_rejected(self):
        with self.assertRaises(frappe.ValidationError):
            dashboard.get_overview("not-a-date")

    def test_native_permission_denial_hides_figures_and_navigation(self):
        with patch.object(frappe, "has_permission", return_value=False), patch.object(frappe, "get_list") as query:
            response = dashboard.get_overview("2026-12-09")
        self.assertFalse(response["schedule"]["available"])
        self.assertFalse(response["counts"]["students"]["available"])
        self.assertEqual(response["navigation"], [])
        query.assert_not_called()

    def test_hidden_filter_field_cannot_leak_through_chart(self):
        with patch.object(dashboard, "get_permitted_fields", return_value=["name"]), patch.object(frappe, "get_list") as query:
            response = dashboard.read_rows("Course Schedule", ["schedule_date"], {"schedule_date": "2026-12-09"})
        self.assertFalse(response["available"])
        query.assert_not_called()

    def test_document_denial_is_checked_after_list_permissions(self):
        with patch.object(frappe, "get_list", return_value=[frappe._dict(name="protected")]), \
             patch.object(dashboard, "check_record", side_effect=frappe.PermissionError):
            response = dashboard.read_rows("Student")
        self.assertEqual(response["rows"], [])

    def test_row_cap_is_disclosed(self):
        rows = [frappe._dict(name="row-" + str(n)) for n in range(dashboard.ROW_LIMIT + 1)]
        with patch.object(frappe, "get_list", return_value=rows), patch.object(dashboard, "check_record"):
            response = dashboard.read_rows("Student")
        self.assertTrue(response["limited"])
        self.assertEqual(len(response["rows"]), dashboard.ROW_LIMIT)

    def test_actual_schedule_data_is_bounded_to_requested_week(self):
        # This operation is intentionally tested without inserting synthetic schedule rows.
        response = dashboard.get_overview("2026-12-09")
        self.assertEqual(response["week_start"], "2026-12-07")
        self.assertEqual(response["week_end"], "2026-12-13")
        for row in response["schedule"]["rows"]:
            self.assertLessEqual(str(row["schedule_date"]), response["week_end"])
            self.assertGreaterEqual(str(row["schedule_date"]), response["week_start"])
            self.assertNotIn("custom_online_meeting_link", row)
        for group in response["navigation"]:
            for item in group["items"]:
                self.assertTrue(frappe.has_permission(item["doctype"], "read"))


if __name__ == "__main__":
    frappe.init(site="school.localhost")
    frappe.connect()
    try:
        unittest.main()
    finally:
        frappe.db.rollback()
        frappe.destroy()
