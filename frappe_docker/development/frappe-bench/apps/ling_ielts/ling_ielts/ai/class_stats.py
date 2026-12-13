"""Read-only summaries for authorized education staff."""
from collections import Counter, defaultdict

import frappe
from frappe.model import get_permitted_fields

from ling_ielts.ai.config import settings
from ling_ielts.ai.contracts import result
from ling_ielts.ai.security import actor, check_record
from ling_ielts.role_access import persona


STAFF = ("manager", "teacher")
ROLES = {
    "get_center_student_count": ("manager",),
    "list_class_sizes": STAFF,
    "get_class_scores": STAFF,
    "get_class_attendance": STAFF,
}


def require_staff(roles=STAFF):
    if persona(actor()) not in roles:
        frappe.throw("Không có quyền tổng hợp dữ liệu này.", frappe.PermissionError)


def require_fields(dt, fields):
    if not frappe.has_permission(dt, "read") or not set(fields).issubset(get_permitted_fields(dt)):
        frappe.throw("Không đủ quyền xem dữ liệu tổng hợp.", frappe.PermissionError)


def center_count():
    require_staff(("manager",))
    require_fields("Student", ["enabled"])
    rows = frappe.get_list("Student", fields=[{"COUNT": "name", "as": "total"}],
                           filters={"enabled": 1}, order_by="", limit=1)
    return result({"metrics": {"enabled_students": rows[0].total,
        "definition": "Hồ sơ Student đang bật trong phạm vi được xem, kể cả hồ sơ thử nghiệm và chưa xếp lớp. Mỗi hồ sơ tính một lần."}},
        sources=[{"doctype": "Student", "name": "*", "aggregate": "center_count", "fields": ["enabled"]}])


def _group(name):
    require_staff()
    require_fields("Student Group", ["student_group_name", "program", "disabled"])
    group = check_record("Student Group", name)
    if group.disabled:
        frappe.throw("Lớp đã ngừng hoạt động.", frappe.PermissionError)
    members = {r.student for r in group.students if r.active and r.student}
    ref = {"doctype": group.doctype, "name": name, "fields": ["student_group_name", "program", "disabled"],
           "aggregate": "class"}
    return group, members, ref


def class_sizes():
    require_staff()
    require_fields("Student Group", ["disabled"])
    require_fields("Student", ["enabled"])
    cap = settings()["rows_limit"]
    groups = frappe.get_list("Student Group", filters={"disabled": 0}, pluck="name",
                             order_by="name asc", limit=cap + 1)
    records, refs = [], []
    for name in groups[:cap]:
        group, members, ref = _group(name)
        total = 0
        if members:
            total = frappe.get_list("Student", filters={"enabled": 1, "name": ["in", sorted(members)]},
                fields=[{"COUNT": "name", "as": "total"}], order_by="", limit=1)[0].total
        records.append({"student_group": name, "class_name": group.student_group_name,
                        "program": group.program, "active_students": total})
        refs.append(ref)
    return result({"records": records, "metrics": {"definition": "Học viên đang bật, có tên hoạt động trong lớp. Không cộng sĩ số để đếm toàn trung tâm."}},
                  sources=refs, truncated=len(groups) > cap)


def _summary(student_group, grades, from_date=None, to_date=None, course=None):
    from ling_ielts.ai.tools import read_rows

    group, members, ref = _group(student_group)
    refs = [ref]
    metrics = {"student_group": student_group, "program": group.program,
               "from_date": from_date, "to_date": to_date, "course": course,
               "scope": "Học viên đang hoạt động trong lớp, chỉ tính bản ghi đã Submit được phép đọc."}

    def read(dt, fields, filters):
        require_fields(dt, fields)
        response = read_rows(dt, fields, filters)
        if response["metadata"]["truncated"]:
            return None
        refs.extend(response["metadata"]["sources"])
        return response["data"]["records"]

    def incomplete():
        return result({"metrics": metrics, "records": []}, sources=[ref], truncated=True,
                      missing=["Vượt giới hạn dữ liệu, cần thu hẹp khoảng ngày hoặc môn học."])

    students = read("Student", ["student_name", "enabled"],
                    {"name": ["in", sorted(members)], "enabled": 1}) if members else []
    if students is None:
        return incomplete()
    metrics["active_students"] = len(students)
    if not students:
        return result({"metrics": metrics, "records": []}, sources=refs, missing=["active_students"])

    filters = {"student_group": student_group, "docstatus": 1,
               "student": ["in", [s["name"] for s in students]]}
    if grades:
        plans = None
        if course:
            filters["course"] = course
        if from_date:
            if course:
                require_fields("Assessment Plan", ["course"])
            plans = read("Assessment Plan", ["schedule_date", "student_group"], {
                "student_group": student_group, "schedule_date": ["between", [from_date, to_date]],
                "docstatus": 1, **({"course": course} if course else {})})
            if plans is None:
                return incomplete()
            filters["assessment_plan"] = ["in", [p["name"] for p in plans]]
        rows = read("Assessment Result", ["student", "student_group", "assessment_plan", "course",
                    "total_score", "maximum_score"], filters) if plans != [] else []
    else:
        if from_date:
            filters["date"] = ["between", [from_date, to_date]]
        rows = read("Student Attendance", ["student", "student_group", "date", "status"], filters)
    if rows is None:
        return incomplete()
    by_student = defaultdict(list)
    for row in rows:
        by_student[row["student"]].append(row)
    summarize = score_metrics if grades else attendance_metrics
    records = [{"student": s["name"], "student_name": s["student_name"],
                **summarize(by_student[s["name"]])} for s in students]
    metrics.update(summarize(rows))
    metrics["students_with_records"] = sum(r["record_count"] > 0 for r in records)
    return result({"metrics": metrics, "records": records}, sources=refs,
                  missing=[] if rows else ["submitted_results" if grades else "submitted_attendance"])


def score_metrics(rows):
    scales, subjects = defaultdict(list), defaultdict(list)
    for r in rows:
        maximum, score = r["maximum_score"], r["total_score"]
        if maximum and score is not None and 0 <= score <= maximum:
            scales[maximum].append(score)
            subjects[(r["course"], maximum)].append(score)

    def stats(maximum, scores):
        return {"scale": maximum, "count": len(scores), "average": round(sum(scores) / len(scores), 2),
                "min": min(scores), "max": max(scores)}

    return {"record_count": len(rows), "excluded": len(rows) - sum(map(len, scales.values())),
            "per_scale": [stats(k, v) for k, v in scales.items()],
            "per_course": [{"course": c, **stats(k, v)} for (c, k), v in subjects.items()]}


def attendance_metrics(rows):
    counts = Counter(r["status"] for r in rows)
    return {"record_count": len(rows), "counts": dict(counts),
            "present_rate": round(100 * counts["Present"] / len(rows), 2) if rows else None}


def scores(student_group, from_date=None, to_date=None, course=None):
    return _summary(student_group, True, from_date, to_date, course)


def attendance(student_group, from_date=None, to_date=None):
    return _summary(student_group, False, from_date, to_date)


def install(register, text, date):
    base = ["Student Group", "Student"]
    args = {"student_group": text, "from_date": date, "to_date": date}
    register("get_center_student_count", center_count, ["Student"], {},
             "Quản lý: đếm số học viên hiện tại theo hồ sơ Student đang bật, không cộng sĩ số lớp.")
    register("list_class_sizes", class_sizes, base, {},
             "Liệt kê lớp đang hoạt động được phân công hoặc quản lý, mã lớp và sĩ số. Dùng để tìm student_group.")
    register("get_class_scores", scores, base + ["Assessment Result", "Assessment Plan"],
             {**args, "course": text}, "Tổng hợp điểm từng học viên và lớp theo môn, thang điểm. "
             "Trung bình theo lượt kiểm tra. Có thể lọc course và cặp ngày kiểm tra.", required=["student_group"])
    register("get_class_attendance", attendance, base + ["Student Attendance"], args,
             "Tổng hợp chuyên cần từng học viên và lớp theo lượt điểm danh. Có thể lọc cặp ngày.", required=["student_group"])
