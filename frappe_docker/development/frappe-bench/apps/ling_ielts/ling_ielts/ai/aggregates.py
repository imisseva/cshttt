"""Compact staff reports. Raw records and names stay out of multi-class summaries."""

import frappe

from ling_ielts.ai.class_stats import (
    STAFF, _group, attendance, center_count, require_fields, require_staff, scores,
)
from ling_ielts.ai.config import settings
from ling_ielts.ai.contracts import result

MANAGER = ("manager",)
ROLES = {
    "get_my_classes_score_summary": STAFF,
    "get_my_classes_attendance_summary": STAFF,
    "get_students_needing_support": STAFF,
    "get_center_overview": MANAGER,
    "get_center_learning_statistics": MANAGER,
    "get_center_financial_summary": MANAGER,
}
FINANCE_FIELDS = ["company", "currency", "posting_date", "grand_total", "outstanding_amount"]


def _groups():
    require_staff()
    require_fields("Student Group", ["disabled"])
    require_fields("Student", ["enabled"])
    cap = settings()["rows_limit"]
    names = frappe.get_list("Student Group", filters={"disabled": 0}, pluck="name",
                            order_by="name asc", limit=cap + 1)
    for name in names[:cap]:
        _, members, ref = _group(name)
        active = frappe.get_list("Student", filters={"enabled": 1, "name": ["in", sorted(members)]},
                                 pluck="name", limit=0) if members else []
        yield name, active, ref, len(names) > cap


def overview():
    require_staff(MANAGER)
    answer = center_count()
    assigned = set()
    sizes = []
    for _, active, ref, truncated in _groups():
        if truncated:
            return result(answer["data"], sources=answer["metadata"]["sources"],
                          truncated=True, missing=["class_totals"])
        sizes.append(len(active))
        assigned.update(active)
        answer["metadata"]["sources"].append(ref)
    answer["data"]["metrics"].update(enabled_classes=len(sizes), empty_classes=sizes.count(0),
                                       distinct_students_in_classes=len(assigned))
    return answer


def financial(from_date=None, to_date=None):
    require_staff(MANAGER)
    require_fields("Fees", FINANCE_FIELDS)
    filters = {"docstatus": 1}
    if from_date:
        filters["posting_date"] = ["between", [from_date, to_date]]
    rows = frappe.get_list("Fees", filters=filters, fields=["company", "currency",
        {"COUNT": "name", "as": "invoices"}, {"SUM": "grand_total", "as": "billed"},
        {"SUM": "outstanding_amount", "as": "outstanding"}],
        group_by="company, currency", order_by="company asc, currency asc", limit=0)
    return result({"metrics": {"from_date": from_date, "to_date": to_date,
        "scope": "Fees đã Submit theo ngày ghi sổ, tổng phí và dư nợ hiện tại. Không phải dòng tiền thực thu. Tách công ty và tiền tệ."},
        "records": [dict(r, billed=float(r.billed or 0), outstanding=float(r.outstanding or 0)) for r in rows]},
        missing=[] if rows else ["submitted_fees"],
        sources=[{"doctype": "Fees", "name": "*", "aggregate": "finance"}])


def _grades(filters, period):
    require_fields("Assessment Result", ["student_group", "student", "total_score", "maximum_score", "assessment_plan"])
    require_fields("Assessment Plan", ["schedule_date", "student_group"])
    if period:
        plans = frappe.get_list("Assessment Plan", filters={"student_group": filters["student_group"],
            "docstatus": 1, "schedule_date": period}, pluck="name", limit=0)
        if not plans:
            return []
        filters["assessment_plan"] = ["in", plans]
    # Group by score in SQL, then discard invalid values and weight by their frequency.
    rows = frappe.get_list("Assessment Result", filters=filters, fields=["maximum_score", "total_score",
        {"COUNT": "name", "as": "n"}], group_by="maximum_score, total_score", order_by="maximum_score asc", limit=0)
    scales = {}
    for r in rows:
        if r.maximum_score and r.total_score is not None and 0 <= r.total_score <= r.maximum_score:
            count, total = scales.get(r.maximum_score, (0, 0))
            scales[r.maximum_score] = (count + r.n, total + r.n * r.total_score)
    return [{"scale": k, "tests": n, "average": round(float(total / n), 2)} for k, (n, total) in scales.items()]


def _attendance(filters, period):
    require_fields("Student Attendance", ["student_group", "student", "status", "date"])
    if period:
        filters["date"] = period
    rows = frappe.get_list("Student Attendance", filters=filters,
        fields=["status", {"COUNT": "name", "as": "n"}], group_by="status", order_by="", limit=0)
    counts = {r.status: r.n for r in rows}
    total = sum(counts.values())
    return {"counts": counts, "present_rate": round(100 * counts.get("Present", 0) / total, 2) if total else None}


def _classes(kind, from_date, to_date):
    require_staff(MANAGER if kind == "learning" else STAFF)
    period = ["between", [from_date, to_date]] if from_date else None
    refs, records = [], []
    truncated = False
    for group, active, ref, truncated in _groups():
        ref["aggregate"] = kind
        refs.append(ref)
        record = {"class": group, "students": len(active)}
        filters = {"student_group": group, "docstatus": 1, "student": ["in", active]}
        if kind in ("grades", "learning"):
            record["scores"] = _grades(filters.copy(), period) if active else []
        if kind in ("attendance", "learning"):
            record.update(_attendance(filters.copy(), period) if active else {"counts": {}, "present_rate": None})
        records.append(record)
    metrics = {"classes_read": len(records), "from_date": from_date, "to_date": to_date,
        "scope": "Lớp đang bật được phép xem, thành viên đang hoạt động. Chỉ tính bản ghi Submit. Điểm theo lượt bài hợp lệ từng thang, chuyên cần theo lượt điểm danh."}
    if kind != "attendance":
        metrics["classes_with_scores"] = sum(bool(r["scores"]) for r in records)
    if kind != "grades":
        metrics["classes_with_attendance"] = sum(bool(r["counts"]) for r in records)
    return result({"metrics": metrics, "records": records}, sources=refs, truncated=truncated,
                  missing=[] if records else ["active_classes"])


def my_scores(from_date=None, to_date=None):
    return _classes("grades", from_date, to_date)


def my_attendance(from_date=None, to_date=None):
    return _classes("attendance", from_date, to_date)


def learning(from_date=None, to_date=None):
    return _classes("learning", from_date, to_date)


def support(student_group, min_band=None, min_attendance=None, from_date=None, to_date=None):
    require_staff()
    flags, refs, missing = {}, [], []
    for limit, source in ((min_band, scores), (min_attendance, attendance)):
        if limit is None:
            continue
        report = source(student_group, from_date, to_date)
        if report["metadata"]["truncated"]:
            return report
        refs.extend(report["metadata"]["sources"])
        missing.extend(report["metadata"]["missing_data"])
        for row in report["data"]["records"]:
            if source is scores:
                metric = "average_on_9"
                value = next((s["average"] for s in row["per_scale"] if s["scale"] == 9), None)
            else:
                metric = "present_rate"
                value = row["present_rate"]
            if value is not None and value < limit:
                flags.setdefault(row["student"], {"student_name": row["student_name"], "student": row["student"]})[metric] = value
    return result({"metrics": {"class": student_group, "count": len(flags), "below_band": min_band,
                   "below_attendance_percent": min_attendance, "rule": "Dưới ít nhất một ngưỡng đã nêu, bỏ qua dữ liệu thiếu."},
                   "records": list(flags.values())}, sources=refs, missing=missing)


def install(register, registry, text, date):
    dates = {"from_date": date, "to_date": date}
    base = ["Student Group", "Student"]
    grade = ["Assessment Plan", "Assessment Result"]
    presence = ["Student Attendance"]
    for name, fn, dt, desc in [
        ("get_my_classes_score_summary", my_scores, base + grade, "Điểm trung bình của tất cả lớp đang phụ trách trong một lần gọi."),
        ("get_my_classes_attendance_summary", my_attendance, base + presence, "Chuyên cần của tất cả lớp đang phụ trách trong một lần gọi."),
        ("get_center_learning_statistics", learning, base + grade + presence, "Quản lý: tổng hợp điểm và điểm danh tất cả lớp trung tâm."),
        ("get_center_financial_summary", financial, ["Fees"], "Quản lý: tổng học phí và dư nợ từng công ty, loại tiền theo ngày ghi sổ."),
    ]:
        register(name, fn, dt, dates, desc + " Bỏ cả hai ngày để xem mọi kỳ.", required=[])
    register("get_center_overview", overview, base, {}, "Tổng quan trung tâm: học viên đang bật, đã xếp lớp, số lớp và lớp trống.")
    register("get_students_needing_support", support, base + grade + presence,
        {**dates, "student_group": text, "min_band": {"type": "number", "minimum": 0, "maximum": 9},
         "min_attendance": {"type": "number", "minimum": 0, "maximum": 100}},
        "Lọc học viên trong một lớp theo ngưỡng người dùng nêu: điểm TB thang 9 hoặc % chuyên cần thấp hơn ngưỡng. Hỏi ngưỡng nếu thiếu.",
        required=["student_group"])
    registry["get_students_needing_support"]["schema"]["anyOf"] = [{"required": ["min_band"]}, {"required": ["min_attendance"]}]
