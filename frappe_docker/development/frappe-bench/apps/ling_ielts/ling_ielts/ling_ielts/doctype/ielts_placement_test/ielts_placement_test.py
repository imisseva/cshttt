# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


SKILL_FIELDS = ("listening", "reading", "writing", "speaking")

BAND_PROGRAM_TOKENS = (
    (3.0, 3.5, ("3.0", "3.5")),
    (4.0, 4.5, ("4.0", "4.5")),
    (5.0, 5.5, ("5.0", "5.5")),
    (6.0, 6.5, ("6.0", "6.5")),
    (7.0, 8.0, ("7.0", "8.0")),
)


@frappe.whitelist()
def get_suggested_program(overall_band):
    """Tìm Program tương ứng với overall_band theo bảng cấp độ Ling IELTS."""
    band = flt(overall_band)
    target_tokens = None
    for low, high, tokens in BAND_PROGRAM_TOKENS:
        if low <= band <= high:
            target_tokens = tokens
            break
    if not target_tokens:
        return None

    programs = frappe.get_all("Program", pluck="name", order_by="name asc")
    for prog in programs:
        if "[demo]" not in prog.casefold() and all(token in prog for token in target_tokens):
            return prog
    return None


def calculate_ielts_overall_band(listening, reading, writing, speaking):
    """BR-STU-03: Trung bình cộng 4 kỹ năng, làm tròn nửa-lên tới 0.5 gần nhất theo chuẩn IELTS."""
    total = (
        Decimal(str(flt(listening)))
        + Decimal(str(flt(reading)))
        + Decimal(str(flt(writing)))
        + Decimal(str(flt(speaking)))
    )
    average = total / Decimal("4")
    rounded_half = (average * Decimal("2")).quantize(Decimal("1"), rounding=ROUND_HALF_UP) / Decimal("2")
    return float(rounded_half)


class IELTSPlacementTest(Document):
    def before_validate(self):
        if self.student and not self.candidate_name:
            student_name = frappe.db.get_value("Student", self.student, "student_name")
            if student_name:
                self.candidate_name = student_name

    def validate(self):
        # AC-02.2: Đủ 4 kỹ năng và mỗi điểm phải nằm trong thang 0–9
        for field in SKILL_FIELDS:
            raw = getattr(self, field, None)
            if raw is None or raw == "":
                frappe.throw(_("Vui lòng nhập đầy đủ điểm {0} (AC-02.2).").format(field.title()))
            try:
                score = Decimal(str(raw).strip())
            except InvalidOperation:
                frappe.throw(_("Điểm {0} phải là số từ 0 đến 9.").format(field.title()))
            if not score.is_finite() or score < 0 or score > 9:
                frappe.throw(
                    _("Điểm {0} ({1}) phải nằm trong thang 0–9 (AC-02.2).").format(field.title(), score)
                )

        # BR-STU-03: Tự tính overall_band làm tròn 0.5
        self.overall_band = calculate_ielts_overall_band(
            self.listening,
            self.reading,
            self.writing,
            self.speaking,
        )

        # BR-STU-05: Chỉ tiếp nhận học viên có band tổng từ 3.0 đến 8.0
        if self.overall_band < 3.0 or self.overall_band > 8.0:
            frappe.throw(
                _("Band tổng ({0}) nằm ngoài phạm vi tiếp nhận 3.0–8.0 của trung tâm (BR-STU-05).").format(
                    self.overall_band
                )
            )

        # Tự động gợi ý Program nếu chưa chọn hoặc điểm kỹ năng thay đổi
        score_changed = self.is_new() or any(self.has_value_changed(f) for f in SKILL_FIELDS)
        if not self.suggested_program or score_changed:
            matched_program = get_suggested_program(self.overall_band)
            self.suggested_program = matched_program
