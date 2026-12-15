"""Fee Category seeding patch tests against real Frappe documents."""
import frappe
from frappe.tests import IntegrationTestCase

from ling_ielts.patches.fee_categories import DEFAULT_FEE_CATEGORIES, execute


class TestFeeCategoriesPatch(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.savepoint("fee_categories_patch_test")

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="fee_categories_patch_test")
        super().tearDown()

    def test_seeds_default_fee_categories_idempotently(self):
        if not frappe.db.exists("Item Group", "Fee Component"):
            self.skipTest("Item Group 'Fee Component' is not installed on this site")
        execute()
        execute()
        for name, _description in DEFAULT_FEE_CATEGORIES:
            self.assertTrue(frappe.db.exists("Fee Category", name))
