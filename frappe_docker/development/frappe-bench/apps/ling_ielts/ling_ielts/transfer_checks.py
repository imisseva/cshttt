"""Transfer evidence: explicit IELTS bands and a complete scheduled course."""
import frappe
from frappe import _
from frappe.utils import flt, getdate
from ling_ielts.transfer_credit import quote

ELIGIBLE_ASSESSMENT_KINDS = ("Giữa kỳ", "Cuối kỳ", "Định kỳ", "Cuối tháng", "Tuần")


def check_levels(doc):
    old = flt(frappe.db.get_value("Program", doc.current_program, "custom_ielts_upper_band"))
    new = flt(frappe.db.get_value("Program", doc.new_program, "custom_ielts_upper_band"))
    if not 0 < old < new <= 9:
        frappe.throw(_("Hãy cấu hình cận trên band IELTS cho hai Program. Cấp mới phải cao hơn cấp hiện tại (BR-TR-08)."))
    return old


def assessment_evidence(doc, upper_band):
    reason = doc.transfer_reason or ""
    if "BR-TR-01b" in reason:
        if not doc.proposed_by or not doc.transfer_justification:
            frappe.throw(_("Đề xuất giữa kỳ cần chọn giáo viên đề xuất và nhập căn cứ đề xuất."))
    elif "BR-TR-01a" not in reason and "Đạt điểm vượt cấp" not in reason:
        frappe.throw(_("Hãy chọn lý do chuyển cấp qua bài kiểm tra hoặc giáo viên đề xuất."))

    plan_filters = {
        "student_group": doc.current_student_group,
        "docstatus": 1,
        "custom_ling_assessment_kind": ["in", list(ELIGIBLE_ASSESSMENT_KINDS)],
    }
    if doc.review_period_start:
        plan_filters["schedule_date"] = [">=", getdate(doc.review_period_start)]

    plans = frappe.get_list(
        "Assessment Plan",
        filters=plan_filters,
        fields=["name", "schedule_date", "custom_ling_assessment_kind"],
        limit_page_length=0,
    )

    evidence = []
    has_any_result = False
    has_invalid_scale = False
    for plan in plans:
        if plan.custom_ling_assessment_kind not in ELIGIBLE_ASSESSMENT_KINDS:
            continue
        results = frappe.get_list(
            "Assessment Result",
            filters={"assessment_plan": plan.name, "student": doc.student, "docstatus": 1},
            fields=["name", "maximum_score", "total_score"],
            limit_page_length=0,
        )
        for r in results:
            has_any_result = True
            # No implicit conversion of percentages or arbitrary school grades.
            if flt(r.maximum_score) != 9 or not 0 <= flt(r.total_score) <= 9:
                has_invalid_scale = True
                continue
            if flt(r.total_score) > upper_band:
                evidence.append(r.name)

    if not evidence:
        if has_invalid_scale:
            frappe.throw(_("Kết quả kiểm tra phải dùng thang band 0–9 để xét chuyển cấp."))
        if has_any_result:
            frappe.throw(
                _("Chưa có bài kiểm tra (Giữa kỳ / Cuối kỳ / Định kỳ / Tuần / Cuối tháng) nào vượt cận trên band hiện tại ({0}).").format(upper_band)
            )
        frappe.throw(_("Cần ít nhất một kết quả kiểm tra đã Submit (Giữa kỳ, Cuối kỳ hoặc Định kỳ) vượt cận trên band hiện tại."))
    return evidence


def refresh_transfer_checks(doc):
    upper = check_levels(doc)
    if not frappe.has_permission("Assessment Result", "read"):
        frappe.throw(_("Bạn cần quyền đọc kết quả đánh giá."), frappe.PermissionError)
    evidence = assessment_evidence(doc, upper)
    values = quote(doc, strict=True)
    doc.update(values)
    return {**values, "evidence": evidence}
