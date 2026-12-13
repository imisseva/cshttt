"""Resolve plan links from authorized student placement and explicit IELTS goals."""
import re

import frappe

from ling_ielts.learning_plans.service import own_student
from ling_ielts.ling_ielts.doctype.level_transfer_request.level_transfer_request import _student_placement


def current_level():
    program = _student_placement(own_student())["current_program"]
    return program if program and frappe.has_permission("Program", "read", doc=program) else ""


def resolve_target(goal, selected=""):
    if selected:
        if not isinstance(selected, str):
            frappe.throw("Cấp độ mục tiêu không hợp lệ.")
        frappe.get_doc("Program", selected).check_permission("read")
        return selected
    if not frappe.has_permission("Program", "read"):
        return ""
    programs = frappe.get_list("Program", fields=["name", "program_name", "custom_ielts_upper_band"], limit=0)
    return infer_target(goal, programs)


def infer_target(goal, programs):
    text = goal.strip().lower().replace(",", ".").replace("–", "-").replace("—", "-")
    number = r"[0-9](?:\.[05])?"
    suffix = r"(?!\d|\.\d|/|\s*(?:ngày|tuần|tháng|buổi|giờ|phút|bài|năm))"
    value = rf"({number})(?:\s*-\s*({number}))?{suffix}"
    hint = r"(?:\b(?:lên|đạt|đến|nhắm tới|mục tiêu|kỳ vọng|mong muốn|target|to)|->|→)"
    words = r"\s*[:=]?\s*(?:(?:là|band|điểm|ielts|overall|mức|level)\s*)*"
    matches = re.findall(hint + words + value, text)
    if not matches:
        if re.search(r"\b(?:hiện tại|đang ở|đầu vào|từ)\b", text):
            return ""
        matches = re.findall(r"(?:^|\b(?:ielts|band|level|cấp độ)\s*)" + value, text)
    if not matches:
        return ""
    score, end = matches[-1]
    candidates = []
    for row in programs:
        name = row.program_name or row.name
        pair = re.search(r"(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)", name)
        if not pair or "ielts" not in name.lower():
            continue
        low, high = map(float, pair.groups())
        if end:
            if (low, high) == (float(score), float(end)):
                return row.name
        else:
            upper = float(row.custom_ielts_upper_band or high)
            if low <= float(score) <= upper:
                candidates.append((upper, row.name))
    # At a shared boundary, choose the program whose exit band is the requested score.
    return min(candidates)[1] if candidates else ""
