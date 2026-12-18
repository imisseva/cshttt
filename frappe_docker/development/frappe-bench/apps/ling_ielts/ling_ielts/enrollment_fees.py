"""Permission-aware shortcuts from placement and enrollment to tuition."""
import frappe
from frappe import _
from frappe.utils import today


def academic_defaults():
    day = today()
    years = frappe.get_list("Academic Year", filters={
        "year_start_date": ["<=", day], "year_end_date": [">=", day],
    }, pluck="name", limit_page_length=2) if frappe.has_permission("Academic Year", "read") else []
    if len(years) != 1:
        return {}
    result = {"academic_year": years[0]}
    if frappe.has_permission("Academic Term", "read"):
        terms = frappe.get_list("Academic Term", filters={
            **result, "term_start_date": ["<=", day], "term_end_date": [">=", day],
        }, pluck="name", limit_page_length=2)
        if len(terms) == 1:
            result["academic_term"] = terms[0]
    return result


def _enrollment(name):
    doc = frappe.get_doc("Program Enrollment", name)
    doc.check_permission("read")
    if doc.docstatus == 2 or not frappe.has_permission("Fee Structure", "read"):
        frappe.throw(_("Bạn không được xem biểu phí của ghi danh này."), frappe.PermissionError)
    return doc


def _structures(doc):
    base = {"program": doc.program, "academic_year": doc.academic_year, "docstatus": ["<", 2]}
    for term in dict.fromkeys([doc.academic_term or None, None]):
        for category in dict.fromkeys([doc.student_category or None, None]):
            rows = frappe.get_list("Fee Structure", filters={
                **base, "academic_term": term or ["is", "not set"],
                "student_category": category or ["is", "not set"],
            }, fields=["name", "company", "total_amount", "docstatus"],
                order_by="docstatus desc, modified desc", limit_page_length=0)
            if rows:
                return rows
    return []


def _invoices(doc):
    if not frappe.has_permission("Fees", "read"):
        return []
    return frappe.get_list("Fees", filters={
        "program_enrollment": doc.name, "student": doc.student,
        "docstatus": ["<", 2],
    }, fields=["name", "fee_structure", "docstatus", "custom_ling_transfer_request"], order_by="docstatus desc, modified desc",
        limit_page_length=0)


@frappe.whitelist()
def billing_options(enrollment):
    doc = _enrollment(enrollment)
    return {"structures": _structures(doc), "fees": _invoices(doc)}


@frappe.whitelist()
def make_tuition(source_name, target_doc=None):
    """Build an unsaved form. Never issue or submit the fee on a button click."""
    doc = _enrollment(source_name)
    if not (frappe.has_permission("Fees", "create") and frappe.has_permission("Fees", "read")):
        frappe.throw(_("Bạn không có quyền lập phiếu học phí."), frappe.PermissionError)
    if doc.docstatus != 1 or _invoices(doc):
        frappe.throw(_("Hãy xác nhận ghi danh và kiểm tra phiếu học phí đã có trước khi tạo."))
    selected = (frappe.flags.args or {}).get("structure")
    if not any(r.name == selected and r.docstatus == 1 for r in _structures(doc)):
        frappe.throw(_("Hãy chọn biểu phí đã xác nhận đúng khóa và kỳ học."))
    structure = frappe.get_doc("Fee Structure", selected)
    structure.check_permission("read")
    fee = frappe.new_doc("Fees")
    fee.update(dict(student=doc.student, student_name=doc.student_name, program_enrollment=doc.name,
                    program=doc.program, academic_year=doc.academic_year, academic_term=doc.academic_term,
                    student_category=doc.student_category, company=structure.company,
                    fee_structure=structure.name, receivable_account=structure.receivable_account,
                    income_account=structure.custom_ling_income_account, cost_center=structure.cost_center,
                    posting_date=today(), components=[]))
    for row in structure.components:
        fee.append("components", dict(fees_category=row.fees_category, description=row.description,
                                      amount=row.amount))
    fee.grand_total = fee.outstanding_amount = sum(row.amount or 0 for row in fee.components)
    return fee
