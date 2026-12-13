"""Manager review only. No bank or VNPay call is made."""
import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

DT = "Transfer Refund Request"
ROLES = ("Education Manager", "System Manager")
PENDING, APPROVED, DONE, REJECTED, VOID = "Chờ duyệt", "Đã duyệt", "Đã hoàn thủ công", "Từ chối", "Đã hủy"


class TransferRefundRequest(Document):
    def validate(self):
        transfer = frappe.get_doc("Level Transfer Request", self.transfer_request)
        if (transfer.docstatus != 1 or transfer.student != self.student or self.amount <= 0
                or transfer.surplus_credit != self.amount):
            frappe.throw("Yêu cầu hoàn tiền không khớp đề xuất chuyển cấp đã xác nhận.")
        if self.is_new():
            if not self.flags.from_transfer:
                frappe.throw("Chỉ tạo yêu cầu hoàn tiền khi chuyển lớp thành công.")
            return
        if not set(frappe.get_roles()).intersection(ROLES):
            frappe.throw("Chỉ quản lý được xử lý hoàn tiền.", frappe.PermissionError)
        old = self.get_doc_before_save()
        if any(self.has_value_changed(k) for k in ("transfer_request", "student", "company", "amount",
                                                  "reviewed_by", "reviewed_at", "paid_by", "paid_at")):
            frappe.throw("Không được sửa số tiền, nguồn hoặc thông tin xác nhận.")
        transitions = {PENDING: (APPROVED, REJECTED), APPROVED: (DONE, REJECTED)}
        if old.status not in transitions or self.status not in (*transitions[old.status], old.status):
            frappe.throw("Trạng thái không hợp lệ. Cần duyệt trước khi xác nhận hoàn tiền.")
        if self.status == REJECTED and not (self.notes or "").strip():
            frappe.throw("Hãy ghi lý do từ chối.")
        if self.status == DONE:
            if not (self.payment_reference or "").strip():
                frappe.throw("Nhập mã chứng từ sau khi hoàn tiền thủ công.")
            self.paid_by, self.paid_at = frappe.session.user, now_datetime()
        elif self.payment_reference:
            frappe.throw("Chỉ nhập mã chứng từ khi đã hoàn tiền.")
        if old.status != self.status and self.status in (APPROVED, REJECTED):
            self.reviewed_by, self.reviewed_at = frappe.session.user, now_datetime()

    def on_trash(self):
        frappe.throw("Không được xóa lịch sử hoàn tiền.")


def request_refund(transfer):
    doc = frappe.get_doc(dict(doctype=DT, transfer_request=transfer.name, student=transfer.student,
                              company=transfer._get_company(), amount=transfer.surplus_credit, status=PENDING))
    doc.flags.from_transfer = True
    doc.insert(ignore_permissions=True)
    recipients = set(frappe.get_all("Has Role", filters={"parenttype": "User", "role": ["in", ROLES]}, pluck="parent"))
    recipients.add("Administrator")
    for user in sorted(recipients):
        if not frappe.db.get_value("User", user, "enabled") or not frappe.has_permission(DT, "read", doc=doc, user=user):
            continue
        frappe.get_doc(dict(doctype="Notification Log", type="Alert", for_user=user,
                            from_user=frappe.session.user, subject=f"Yêu cầu hoàn học phí {doc.name} chờ duyệt",
                            document_type=DT, document_name=doc.name)).insert(ignore_permissions=True)
    return doc


def void_refund(transfer_name):
    row = frappe.db.get_value(DT, {"transfer_request": transfer_name}, ["name", "status"],
                              as_dict=True, for_update=True)
    if not row:
        return
    if row.status == DONE:
        frappe.throw("Đã hoàn tiền thủ công. Hãy đối chiếu với kế toán trước khi hủy chuyển lớp.")
    frappe.db.set_value(DT, row.name, "status", VOID)
