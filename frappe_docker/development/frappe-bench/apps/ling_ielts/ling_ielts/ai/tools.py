"""Fixed read operations. Query helpers are internal and never exposed as tools."""
import json
import traceback
from collections import Counter

import frappe
from frappe.model import get_permitted_fields
from frappe.utils import add_days, getdate, nowdate

from ling_ielts.ai.config import settings
from ling_ielts.ai.contracts import AgentError, result, validate_result
from ling_ielts.ai.security import actor, check_record, check_student, fresh_permissions

DATASETS = {
    "assessment": ("Assessment Result", ["student", "assessment_plan", "course", "program", "total_score", "maximum_score", "comment"], {"docstatus": 1}),
    "attendance": ("Student Attendance", ["student", "date", "course_schedule", "student_group", "status"], {"docstatus": 1}),
    "placement": ("IELTS Placement Test", ["student", "test_date", "listening", "reading", "writing", "speaking", "overall_band", "suggested_program"], {}),
    "enrollment": ("Program Enrollment", ["student", "program", "enrollment_date", "academic_year", "academic_term"], {"docstatus": 1}),
    "level": ("Level Transfer Request", ["student", "current_program", "new_program", "current_student_group", "new_student_group", "status", "docstatus"], {}),
    "fees": ("Fees", ["student", "program", "company", "currency", "grand_total", "outstanding_amount", "posting_date"], {"docstatus": 1}),
    "leave": ("Student Leave Application", ["student", "course_schedule", "from_date", "to_date", "custom_leave_status", "docstatus"], {}),
}


def read_rows(doctype, fields, filters, limit=None):
    if not frappe.has_permission(doctype, "read"):
        frappe.throw("Record access denied.", frappe.PermissionError)
    permitted = set(get_permitted_fields(doctype, user=actor()))
    allowed = [f for f in fields if f in permitted]
    missing = ["field:" + doctype + "." + f for f in fields if f not in permitted]
    cap = min(limit or settings()["rows_limit"], settings()["rows_limit"])
    rows = frappe.get_list(doctype, fields=["name", *allowed], filters=filters,
                           order_by="creation asc, name asc", limit=cap + 1)
    data, refs = [], []
    for row in rows[:cap]:
        check_record(doctype, row.name)
        data.append(dict(row))
        refs.append({"doctype": doctype, "name": row.name, "fields": allowed})
    return result({"records": json.loads(frappe.as_json(data))}, missing=missing, sources=refs, truncated=len(rows) > cap)


def student_data(kind, student):
    check_student(student)
    dt, fields, filters = DATASETS[kind]
    answer = read_rows(dt, fields, {**filters, "student": student})
    answer["metadata"]["sources"].append({"doctype": "Student", "name": student})
    return answer


def get_student_profile(student):
    check_student(student)
    return read_rows("Student", ["student_name", "enabled"], {"name": student})


def attendance_summary(student):
    answer = student_data("attendance", student)
    rows = answer["data"]["records"]
    if any("status" not in r for r in rows):
        answer["metadata"]["missing_data"].append("attendance_status")
        return answer
    counts = Counter(r["status"] for r in rows)
    answer["data"]["counts"] = dict(counts)
    answer["data"]["record_count"] = len(rows)
    answer["data"]["present_rate"] = round(100 * counts["Present"] / len(rows), 2) if rows and not answer["metadata"]["truncated"] else None
    answer["data"]["denominator"] = "Submitted attendance records; not total scheduled lessons."
    if not rows:
        answer["metadata"]["missing_data"].append("submitted_attendance")
    return answer


def level_history(student):
    first = safe_call(lambda: student_data("enrollment", student), {})
    second = safe_call(lambda: student_data("level", student), {})
    missing = [{"section": key, "reason": value["error"]["code"]} for key, value in [("enrollments", first), ("transfers", second)] if not value["success"]]
    return result({"enrollments": first["data"].get("records"), "transfers": second["data"].get("records")},
                  missing=missing + first["metadata"]["missing_data"] + second["metadata"]["missing_data"],
                  sources=first["metadata"]["sources"] + second["metadata"]["sources"],
                  truncated=first["metadata"]["truncated"] or second["metadata"]["truncated"])


def assessment_results(student):
    answer = student_data("assessment", student)
    for row in answer["data"]["records"]:
        try:
            plan = check_record("Assessment Plan", row["assessment_plan"])
            fields = get_permitted_fields(plan.doctype)
            used = []
            for field, key in [("schedule_date", "assessment_date"), ("custom_ling_assessment_kind", "assessment_kind")]:
                if field in fields:
                    row[key] = str(plan.get(field)) if plan.get(field) is not None else None
                    used.append(field)
            answer["metadata"]["sources"].append({"doctype": plan.doctype, "name": plan.name, "fields": used})
        except (frappe.PermissionError, frappe.DoesNotExistError):
            answer["metadata"]["missing_data"].append("assessment_date_or_kind_unavailable")
    return answer


def learning_metrics(rows, truncated=False):
    comparable = [r for r in rows if r.get("maximum_score") == 9 and r.get("total_score") is not None and 0 <= r["total_score"] <= 9]
    groups = {}
    for row in comparable:
        if row.get("course") and row.get("assessment_kind") and row.get("assessment_date"):
            key = (row["course"], row["assessment_kind"])
            dates = groups.setdefault(key, {})
            dates.setdefault(row["assessment_date"], []).append(row["total_score"])
    trends = []
    if not truncated:
        for (course, kind), dates in groups.items():
            ordered = sorted(dates)
            if len(ordered) >= 2:
                first, last = ordered[0], ordered[-1]
                before, after = sum(dates[first]) / len(dates[first]), sum(dates[last]) / len(dates[last])
                trends.append({"course": course, "assessment_kind": kind, "first_date": first, "last_date": last,
                               "first_score": round(before, 2), "last_score": round(after, 2), "score_change": round(after - before, 2)})
    return {"average_score_on_scale_9": round(sum(r["total_score"] for r in comparable) / len(comparable), 2) if comparable and not truncated else None,
            "assessment_count_on_scale_9": len(comparable), "trend": None, "per_course_trends": trends,
            "limitations": ["Average score is not an IELTS overall band.", "No verified longitudinal four-skill scores, homework, lateness or IELTS target.",
                            "Trends compare dated results of the same course, assessment kind and scale only."]}


def class_overview(student_group):
    check_record("Student Group", student_group)
    return read_rows("Student Group", ["student_group_name", "program", "course", "disabled"], {"name": student_group})


def schedule(from_date=None, to_date=None, instructor=None):
    # The model does not always know "today"; default to an upcoming window so the
    # schedule never comes back empty just because a guessed range missed the dates.
    if not from_date:
        from_date = nowdate()
    if not to_date:
        to_date = add_days(nowdate(), 180)
    filters = {"schedule_date": ["between", [from_date, to_date]], "docstatus": ["<", 2]}
    if instructor:
        check_record("Instructor", instructor)
        filters["instructor"] = instructor
    else:
        students = frappe.get_list("Student", filters={"user": actor()}, pluck="name", limit=2)
        if len(students) != 1:
            raise AgentError("MISSING_MAPPING", "Exactly one linked Student is required for my schedule.")
        check_student(students[0])
        groups = []
        # Exact relationship lookup after Student authorization; parents still need native read permission.
        for name in frappe.get_all("Student Group Student", filters={"parenttype": "Student Group", "student": students[0], "active": 1}, pluck="parent", limit=1000):
            check_record("Student Group", name)
            groups.append(name)
        if not groups:
            return result({"records": []}, missing=["active_student_group"])
        filters["student_group"] = ["in", groups]
    answer = read_rows("Course Schedule", ["student_group", "program", "course", "instructor", "room", "schedule_date", "from_time", "to_time", "custom_session_status", "custom_is_online"], filters)
    if getdate(to_date) < getdate(nowdate()):
        answer["metadata"]["missing_data"].append({"reason": "range_ends_before_today", "today": nowdate()})
    return answer


def progress(student):
    check_student(student)
    parts = {}
    sources, missing = [], []
    truncated = False
    for name, fn in [("profile", get_student_profile), ("assessments", assessment_results),
                     ("attendance", attendance_summary), ("levels", level_history),
                     ("placement", lambda s: student_data("placement", s))]:
        value = safe_call(fn, {"student": student})
        parts[name] = value
        sources.extend(value["metadata"]["sources"])
        missing.extend(value["metadata"]["missing_data"])
        truncated |= value["metadata"]["truncated"]
        if not value["success"]:
            missing.append({"section": name, "reason": value["error"]["code"]})
    assessments = parts["assessments"]["data"].get("records", [])
    return result({"sections": parts, "metrics": learning_metrics(assessments, parts["assessments"]["metadata"]["truncated"])}, missing=missing, sources=sources, truncated=truncated)


STUDENT = {"type": "string", "minLength": 1, "maxLength": 140}
DATE = {"type": "string", "format": "date"}
REGISTRY = {}


def register(name, function, doctypes, properties, description, required=None):
    REGISTRY[name] = {"function": function, "doctypes": doctypes,
        "schema": {"type": "object", "properties": properties,
                   "required": required if required is not None else list(properties), "additionalProperties": False},
        "output_schema": {"type": "object", "required": ["success", "data", "error", "metadata"],
            "properties": {"success": {"type": "boolean"}, "data": {"type": "object"},
                           "error": {"type": ["object", "null"]}, "metadata": {"type": "object"}}, "additionalProperties": False},
        "description": description}


from ling_ielts.ai.resource_tools import install as install_resource_tools
from ling_ielts.ai import aggregates, class_stats, router
REPORT_ROLES = {**class_stats.ROLES, **aggregates.ROLES}
aggregates.install(register, REGISTRY, STUDENT, DATE)
from ling_ielts.role_access import persona
class_stats.install(register, STUDENT, DATE)
install_resource_tools(register)


register("get_student_profile", get_student_profile, ["Student"], {"student": STUDENT}, "Read minimal student profile.")
register("get_student_learning_progress", progress, ["Student"], {"student": STUDENT}, "Read verified learning facts; sections may be unavailable.")
register("get_student_attendance_summary", attendance_summary, ["Student", "Student Attendance"], {"student": STUDENT}, "Summarize submitted attendance with explicit denominator.")
register("get_level_history", level_history, ["Student", "Program Enrollment", "Level Transfer Request"], {"student": STUDENT}, "Read recorded enrollment and transfer history.")
register("get_assessment_results", assessment_results, ["Student", "Assessment Result"], {"student": STUDENT}, "Read submitted results with authorized dates and assessment kinds when available.")
for name, kind in [("get_placement_test_results", "placement"),
                   ("get_student_fee_summary", "fees"), ("get_leave_request_status", "leave")]:
    register(name, lambda student, kind=kind: student_data(kind, student), ["Student", DATASETS[kind][0]], {"student": STUDENT}, "Read authorized " + kind + " records. Empty results differ from access denied.")
register("get_class_overview", class_overview, ["Student Group"], {"student_group": STUDENT}, "Read program and course for an authorized class.")
register("get_my_learning_schedule", schedule, ["Student", "Student Group", "Course Schedule"], {"from_date": DATE, "to_date": DATE}, "Read the authenticated user's linked Student schedule. Omit dates to get upcoming sessions (today..+180 days).", required=[])
register("get_instructor_schedule", schedule, ["Instructor", "Course Schedule"], {"instructor": STUDENT, "from_date": DATE, "to_date": DATE}, "Read an authorized instructor's schedule.")


def reschedule_status(request):
    doc = check_record("Instructor Reschedule Request", request)
    check_record("Course Schedule", doc.course_schedule)
    return read_rows(doc.doctype, ["instructor", "course_schedule", "status", "resolution_type", "makeup_course_schedule", "docstatus"], {"name": request})


register("get_reschedule_request_status", reschedule_status, ["Instructor Reschedule Request", "Course Schedule"], {"request": STUDENT}, "Read an authorized rescheduling request.")


def available():
    role = persona(actor())
    return {name: spec for name, spec in REGISTRY.items() if role in REPORT_ROLES.get(name, (role,))
        and all(frappe.has_permission(dt, "read") for dt in spec["doctypes"])
        and (name != "propose_personal_learning_plan" or "Student" in frappe.get_roles())}


def definitions(message=None):
    allowed = available()
    selected = router.select(message, allowed) if message else allowed
    return [{"type": "function", "function": {"name": name, "description": spec["description"],
            "parameters": spec["schema"]}} for name, spec in allowed.items() if name in selected]


def safe_call(fn, args):
    try:
        return validate_result(fn(**args))
    except AgentError as exc:
        return result(error={"code": exc.code, "message": exc.message})
    except frappe.PermissionError:
        return result(error={"code": "PERMISSION_DENIED", "message": "Access is not authorized."})
    except frappe.DoesNotExistError:
        return result(error={"code": "NOT_FOUND", "message": "Requested record is unavailable."})
    except Exception as exc:
        frames = " > ".join(
            f"{frame.filename.rsplit('/', 1)[-1]}:{frame.lineno}:{frame.name}"
            for frame in traceback.extract_tb(exc.__traceback__)
        )
        frappe.logger("ling_ielts.ai.tools").error(
            "Tool failure name=%s type=%s frames=%s",
            getattr(fn, "__name__", "?"), type(exc).__name__, frames,
        )
        return result(error={"code": "TOOL_FAILURE", "message": "The data source could not be read."})


def execute(name, arguments):
    import jsonschema
    try:
        fresh_permissions()
        if name not in REGISTRY:
            raise AgentError("UNREGISTERED_TOOL", "Tool is not registered.")
        if name not in available():
            raise AgentError("PERMISSION_DENIED", "Tool is not available.")
        args = json.loads(arguments) if isinstance(arguments, str) else arguments
        jsonschema.validate(args, REGISTRY[name]["schema"], format_checker=jsonschema.FormatChecker())
        if name in REPORT_ROLES and ("from_date" in args) != ("to_date" in args):
            raise ValueError("Both dates required")
        if "from_date" in args and (getdate(args["to_date"]) - getdate(args["from_date"])).days not in range(367):
            raise ValueError("Date range")
    except AgentError as exc:
        return result(error={"code": exc.code, "message": exc.message})
    except (ValueError, TypeError, jsonschema.ValidationError):
        return result(error={"code": "INVALID_ARGUMENTS", "message": "Tool arguments are invalid."})
    except frappe.AuthenticationError:
        return result(error={"code": "AUTH_REQUIRED", "message": "An active account is required."})
    answer = safe_call(REGISTRY[name]["function"], args)
    try:
        jsonschema.validate(answer, REGISTRY[name]["output_schema"])
    except jsonschema.ValidationError:
        return result(error={"code": "INVALID_RESULT", "message": "Tool result is invalid."})
    return answer


# Explicit top-level business output contracts per registered operation.
# Record fields are independently limited by read_rows and Frappe field permissions.
OUTPUT_FIELDS = {
    **{key: ["metrics", "records"] for key in aggregates.ROLES},
    "get_center_student_count": ["metrics"], "list_class_sizes": ["metrics", "records"],
    "get_class_scores": ["metrics", "records"], "get_class_attendance": ["metrics", "records"],
    "get_student_profile": ["records"], "get_student_learning_progress": ["sections", "metrics"],
    "get_student_attendance_summary": ["records", "counts", "record_count", "present_rate", "denominator"],
    "get_level_history": ["enrollments", "transfers"],
    "get_assessment_results": ["records"], "get_placement_test_results": ["records"],
    "get_student_fee_summary": ["records"], "get_leave_request_status": ["records"],
    "get_class_overview": ["records"], "get_my_learning_schedule": ["records"],
    "get_instructor_schedule": ["records"], "get_reschedule_request_status": ["records"],
}
for _name, _keys in OUTPUT_FIELDS.items():
    _properties = {}
    for _key in _keys:
        if _key in ("records", "enrollments", "transfers"):
            _properties[_key] = {"type": ["array", "null"], "items": {"type": "object"}}
        elif _key == "record_count":
            _properties[_key] = {"type": "integer", "minimum": 0}
        elif _key == "present_rate":
            _properties[_key] = {"type": ["number", "null"], "minimum": 0, "maximum": 100}
        elif _key == "denominator":
            _properties[_key] = {"type": "string"}
        else:
            _properties[_key] = {"type": "object"}
    REGISTRY[_name]["output_schema"]["properties"]["data"] = {"type": "object", "properties": _properties, "additionalProperties": False}
    REGISTRY[_name]["output_schema"]["properties"]["metadata"] = {
        "type": "object", "required": ["missing_data", "sources", "truncated"],
        "properties": {"missing_data": {"type": "array"}, "sources": {"type": "array", "items": {"type": "object", "required": ["doctype", "name"]}},
                       "truncated": {"type": "boolean"}}, "additionalProperties": False}
