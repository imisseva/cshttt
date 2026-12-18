"""IELTS 4-skill assessment plan & result band calculation + submit notification."""
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _
from frappe.utils import cint, flt

from education.education.api import get_grade
from education.education.doctype.assessment_plan.assessment_plan import AssessmentPlan
from education.education.doctype.assessment_result.assessment_result import AssessmentResult
from ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test import (
    calculate_ielts_overall_band,
)

IELTS_4_SKILLS = ("Listening", "Reading", "Writing", "Speaking")


@frappe.whitelist()
def ensure_ielts_skill_criteria():
    """Ensure the 4 standard IELTS Assessment Criteria records exist."""
    for skill in IELTS_4_SKILLS:
        if not frappe.db.exists("Assessment Criteria", skill):
            frappe.get_doc(
                {
                    "doctype": "Assessment Criteria",
                    "assessment_criteria": skill,
                }
            ).insert(ignore_permissions=True)
    return list(IELTS_4_SKILLS)


def is_ielts_4_skills_plan(plan_name: str | None) -> bool:
    if not plan_name:
        return False
    return bool(cint(frappe.db.get_value("Assessment Plan", plan_name, "custom_is_ielts_4_skills")))


def _parse_skill_score(raw, skill_name: str) -> float:
    if raw is None or raw == "":
        frappe.throw(_("Vui lòng nhập đầy đủ điểm cho kỹ năng {0}.").format(skill_name))
    try:
        score = Decimal(str(raw).strip())
    except InvalidOperation:
        frappe.throw(_("Điểm kỹ năng {0} phải là số từ 0 đến 9.").format(skill_name))
    if not score.is_finite() or score < 0 or score > 9:
        frappe.throw(_("Điểm kỹ năng {0} ({1}) phải nằm trong thang 0–9.").format(skill_name, score))
    return float(score)


def plan_title(plan):
    subject = "IELTS 4 kỹ năng" if plan.get("custom_is_ielts_4_skills") else plan.get("course")
    kind = plan.get("custom_ling_assessment_kind")
    name = (plan.get("assessment_name") or "").strip() or " · ".join(
        part for part in (kind or "Kiểm tra", subject) if part
    )
    date = frappe.utils.getdate(plan.schedule_date).strftime("%d/%m/%Y") if plan.schedule_date else ""
    time = frappe.utils.get_time(plan.from_time).strftime("%H:%M") if plan.get("from_time") is not None else ""
    context = [date, time, plan.get("student_group")]
    if subject and subject.casefold() not in name.casefold():
        context.append(subject)
    suffix = "".join(" · " + part[:40] for part in context if part)
    return name, name[:max(1, 140 - len(suffix))] + suffix


def fill_missing_plan_titles():
    # Backfill only the display field, preserving submitted names and timestamps.
    if not frappe.db.has_column("Assessment Plan", "custom_ling_plan_title"):
        return
    for plan in frappe.get_all("Assessment Plan", filters={"custom_ling_plan_title": ["is", "not set"]},
                               fields=["name", "assessment_name", "schedule_date", "from_time", "course",
                                       "student_group", "custom_ling_assessment_kind", "custom_is_ielts_4_skills"]):
        frappe.db.set_value("Assessment Plan", plan.name, "custom_ling_plan_title",
                            plan_title(plan)[1], update_modified=False)


def assign_assessment_group(plan):
    if plan.get("assessment_group") or not plan.get("schedule_date") or plan.get("from_time") is None:
        return
    plan.check_permission("create" if plan.is_new() else "write")
    kind = plan.get("custom_ling_assessment_kind") or "Kiểm tra"
    day = frappe.utils.getdate(plan.schedule_date)
    start = frappe.utils.get_time(plan.from_time)
    name = f"{kind} · {day:%d-%m-%Y} · {start:%H:%M}"
    dt = "Assessment Group"
    root = frappe.db.get_value(dt, {"is_group": 1, "parent_assessment_group": ["is", "not set"]},
                               "name", for_update=True)
    if not root:
        frappe.throw(_("Cần cấu hình nhóm kiểm tra gốc trong Education."))
    current = frappe.db.get_value(dt, name, ["name", "is_group"], as_dict=True, for_update=True)
    if current and current.is_group:
        frappe.throw(_("Tên đợt kiểm tra đã được dùng cho một nhóm cha."))
    if not current:
        # Only create a leaf under the configured root, without granting catalog access.
        frappe.get_doc(dict(doctype=dt, assessment_group_name=name,
                             parent_assessment_group=root, is_group=0)).insert(ignore_permissions=True)
    plan.assessment_group = name


class LingAssessmentPlan(AssessmentPlan):
    def before_validate(self):
        assign_assessment_group(self)
        self.assessment_name, self.custom_ling_plan_title = plan_title(self)
        if not cint(getattr(self, "custom_is_ielts_4_skills", 0)):
            return
        self.maximum_assessment_score = 9
        if not (self.assessment_criteria or []):
            ensure_ielts_skill_criteria()
            for skill in IELTS_4_SKILLS:
                self.append("assessment_criteria", {"assessment_criteria": skill, "maximum_score": 9})
        else:
            for row in self.assessment_criteria:
                if not flt(row.maximum_score):
                    row.maximum_score = 9

    def validate(self):
        if not cint(getattr(self, "custom_is_ielts_4_skills", 0)) and not getattr(self, "course", None):
            frappe.throw(_("Vui lòng chọn Môn học cho bài kiểm tra."))
        from ling_ielts.ling_room import validate_room_capacity
        validate_room_capacity(getattr(self, "room", None), getattr(self, "student_group", None))
        super().validate()

    def validate_max_score(self):
        if not cint(getattr(self, "custom_is_ielts_4_skills", 0)):
            return super().validate_max_score()
        self.maximum_assessment_score = 9
        criteria_names = [row.assessment_criteria for row in (self.assessment_criteria or []) if row.assessment_criteria]
        if len(criteria_names) != len(IELTS_4_SKILLS) or set(criteria_names) != set(IELTS_4_SKILLS):
            frappe.throw(
                _("Kế hoạch chấm 4 kỹ năng IELTS phải có đủ 4 tiêu chí: {0}.").format(
                    ", ".join(IELTS_4_SKILLS)
                )
            )
        for row in self.assessment_criteria:
            if flt(row.maximum_score) != 9:
                frappe.throw(
                    _("Mỗi kỹ năng IELTS ({0}) phải có Điểm tối đa là 9.").format(row.assessment_criteria)
                )


class LingAssessmentResult(AssessmentResult):
    def validate(self):
        if is_ielts_4_skills_plan(self.assessment_plan):
            self._validate_ielts_4_skills_details()
        super().validate()

    def _validate_ielts_4_skills_details(self):
        rows_by_skill = {}
        for row in self.details or []:
            if row.assessment_criteria in rows_by_skill:
                frappe.throw(_("Kỹ năng {0} bị trùng trong bảng điểm.").format(row.assessment_criteria))
            rows_by_skill[row.assessment_criteria] = row
        if set(rows_by_skill) != set(IELTS_4_SKILLS):
            frappe.throw(
                _("Phiếu kết quả IELTS 4 kỹ năng phải có đủ 4 tiêu chí: {0}.").format(
                    ", ".join(IELTS_4_SKILLS)
                )
            )
        for skill in IELTS_4_SKILLS:
            _parse_skill_score(rows_by_skill[skill].score, skill)

    def validate_grade(self):
        if not is_ielts_4_skills_plan(self.assessment_plan):
            return super().validate_grade()
        self.maximum_score = 9.0
        scores = {}
        for row in self.details:
            score_val = _parse_skill_score(row.score, row.assessment_criteria)
            scores[row.assessment_criteria] = score_val
            row.maximum_score = 9.0
            row.grade = get_grade(self.grading_scale, (score_val / 9.0) * 100)
        self.total_score = calculate_ielts_overall_band(
            scores["Listening"],
            scores["Reading"],
            scores["Writing"],
            scores["Speaking"],
        )
        self.grade = get_grade(self.grading_scale, (flt(self.total_score) / 9.0) * 100)


def notify_assessment_result_submitted(doc, method=None):
    """Send in-app notification to student & guardians when an Assessment Result is submitted."""
    if not getattr(doc, "student", None):
        return
    from ling_ielts.ling_online import _create_in_app_notifications
    from ling_ielts.vnpay import _get_fee_recipient_emails

    recipients = _get_fee_recipient_emails(doc.student)
    if not recipients:
        return

    plan_info = (
        frappe.db.get_value(
            "Assessment Plan",
            doc.assessment_plan,
            ["assessment_name", "custom_ling_assessment_kind", "custom_is_ielts_4_skills"],
            as_dict=True,
        )
        if getattr(doc, "assessment_plan", None)
        else None
    ) or {}
    title = plan_info.get("assessment_name") or getattr(doc, "course", None) or getattr(doc, "assessment_plan", None) or doc.name
    max_score = flt(getattr(doc, "maximum_score", None)) or 9.0
    total_score = flt(getattr(doc, "total_score", None))
    score_label = f"{total_score:g} / {max_score:g}"
    if cint(plan_info.get("custom_is_ielts_4_skills")):
        subject = f"Có điểm kiểm tra mới: {title} (Overall Band {total_score:g})"
    else:
        subject = f"Có điểm kiểm tra mới: {title} ({score_label})"

    parts = []
    if plan_info.get("custom_ling_assessment_kind"):
        parts.append(f"Loại: {plan_info['custom_ling_assessment_kind']}")
    if getattr(doc, "student_group", None):
        parts.append(f"Lớp: {doc.student_group}")
    skill_bits = [
        f"{row.assessment_criteria}: {flt(row.score):g}"
        for row in (getattr(doc, "details", None) or [])
        if row.assessment_criteria and row.score is not None
    ]
    if skill_bits:
        parts.append("Chi tiết: " + ", ".join(skill_bits))
    parts.append(f"Kết quả: {score_label}")
    _create_in_app_notifications(recipients, subject, " · ".join(parts), "Assessment Result", doc.name)
