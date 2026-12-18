"""Regression checks for B01, B02 and BUG-01. No external payments or DB writes."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import frappe

from ling_ielts import ling_fees, vnpay
from ling_ielts.ling_ielts.doctype.level_transfer_request import level_transfer_request as transfer


class TransferDecisionTests(TestCase):
    def decision(self, previous, status, role="manager", reason=None, changed=()):
        old = SimpleNamespace(status=previous) if previous else None
        request = SimpleNamespace(
            status=status, rejection_reason=reason, get_doc_before_save=lambda: old,
            has_value_changed=lambda k: k in changed or (k == "status" and status != previous),
        )
        with patch.object(transfer, "persona", return_value=role):
            transfer.LevelTransferRequest._validate_decision(request)

    def test_manager_cannot_supply_or_rewrite_consent(self):
        for old in (None, "Chờ duyệt", "Học viên từ chối"):
            with self.subTest(old=old), self.assertRaises((frappe.ValidationError, frappe.PermissionError)):
                self.decision(old, "Học viên đồng ý")

    def test_only_pending_proposal_accepts_student_response(self):
        self.decision("Chờ duyệt", "Học viên đồng ý", "student")
        self.decision("Chờ duyệt", "Học viên từ chối", "student", "Giữ lớp")
        with self.assertRaises(frappe.ValidationError):
            self.decision("Chờ duyệt", "Học viên từ chối", "student", " ")
        with self.assertRaises(frappe.PermissionError):
            self.decision("Học viên từ chối", "Chờ duyệt")

    def test_accepted_terms_are_locked(self):
        self.decision("Học viên đồng ý", "Học viên đồng ý")
        for field in ("student", "new_student_group", "new_fee", "rejection_reason"):
            with self.subTest(field=field), self.assertRaises(frappe.PermissionError):
                self.decision("Học viên đồng ý", "Học viên đồng ý", changed=(field,))


class ReceiptTests(TestCase):
    def test_only_positive_fee_allocations_on_receipts_are_checked(self):
        entry = frappe._dict(payment_type="Receive", references=[
            frappe._dict(reference_doctype="Sales Invoice", reference_name="INV", allocated_amount=100),
            frappe._dict(reference_doctype="Fees", reference_name="F", allocated_amount=0),
        ])
        with patch.object(frappe, "get_doc") as get:
            ling_fees.guard_payment_cancellation(entry)
            entry.payment_type = "Pay"
            entry.references[-1].allocated_amount = 100
            ling_fees.guard_payment_cancellation(entry)
            get.assert_not_called()

    def test_active_membership_blocks_cancellation(self):
        entry = frappe._dict(payment_type="Receive", references=[
            frappe._dict(reference_doctype="Fees", reference_name="F", allocated_amount=100),
        ])
        with patch.object(frappe, "get_doc", return_value=frappe._dict(student="S", program="P")), \
                patch.object(frappe.db, "sql", side_effect=[[("Group",)], []]) as query:
            with self.assertRaises(frappe.ValidationError):
                ling_fees.guard_payment_cancellation(entry)
            self.assertEqual(query.call_args.args[1], ("S", "P"))
            ling_fees.guard_payment_cancellation(entry)

    def record(self, status, outstanding, receipts=(), amount="10000"):
        fee = frappe._dict(name="F", docstatus=status, outstanding_amount=outstanding)
        with patch.object(frappe, "get_doc", return_value=fee), patch.object(frappe, "set_user"), \
                patch.object(frappe.db, "sql", return_value=receipts), patch.object(frappe, "log_error"), \
                patch.object(vnpay, "get_payment_entry", side_effect=AssertionError("unexpected payment")):
            return vnpay._record_vnpay_payment("F", "QA-txn", "QA-ref", amount, commit=False)

    def test_invalid_fee_never_returns_success(self):
        for status in (0, 2):
            self.assertFalse(self.record(status, 100))
        self.assertFalse(self.record(1, 0))
        for amount in ("0", "-1", "NaN", "9900", "10100", "10001"):
            self.assertFalse(self.record(1, 100, amount=amount))

    def test_duplicate_requires_matching_receipt(self):
        row = frappe._dict(payment_type="Receive", reference_name="F", allocated_amount=100)
        self.assertTrue(self.record(1, 0, [row]))
        self.assertFalse(self.record(1, 100, [row]))
        self.assertFalse(self.record(1, 0, [row], amount="9900"))
        row.reference_name = "Other"
        self.assertFalse(self.record(1, 0, [row]))
