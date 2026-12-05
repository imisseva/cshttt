"""Explicit Student/Receive adapter for legacy Education Fees in ERPNext v16."""
import frappe
from frappe import _
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry


@frappe.whitelist()
def make_fee_payment(fee_name):
    fee = frappe.get_doc("Fees", fee_name)
    fee.check_permission("read")
    if not frappe.has_permission("Payment Entry", "create"):
        frappe.throw(_("Bạn chưa có quyền lập phiếu thu."), frappe.PermissionError)
    if fee.docstatus != 1 or fee.outstanding_amount <= 0:
        frappe.throw(_("Chỉ lập phiếu thu cho Fees đã Submit và còn nợ."))
    cash = frappe.db.get_value("Company", fee.company, "default_cash_account")
    if not cash:
        frappe.throw(_("Hãy cấu hình tài khoản tiền mặt mặc định cho Company."))
    return get_payment_entry("Fees", fee.name, party_type="Student", payment_type="Receive",
                             party_amount=fee.outstanding_amount, bank_account=cash).as_dict()
