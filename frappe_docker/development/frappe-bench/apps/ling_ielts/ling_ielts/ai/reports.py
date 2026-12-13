"""Report creation, storage and delivery are backend operations, never LLM tools."""
import json

import frappe
from frappe.utils import getdate, now_datetime, add_days, get_first_day

from ling_ielts.ai import tools, deepseek
from ling_ielts.ai.agent import SYSTEM, final_output
from ling_ielts.ai.config import settings, require_enabled
from ling_ielts.ai.contracts import AgentError
from ling_ielts.ai.security import actor, check_student, fresh_permissions, scope_valid
from ling_ielts.ai.storage import byte_budget, managed_write


def report_facts(student, start, end):
    answer = tools.progress(student)
    sections = answer["data"]["sections"]
    for kind, date_field in [("attendance", "date"), ("placement", "test_date"), ("assessments", "assessment_date")]:
        part = sections[kind]
        rows = part["data"].get("records", [])
        kept = []
        for row in rows:
            date = row.get(date_field)
            if kind == "assessments" and row.get("assessment_plan"):
                try:
                    plan = tools.check_record("Assessment Plan", row["assessment_plan"])
                    if "schedule_date" in tools.get_permitted_fields(plan.doctype):
                        date = plan.schedule_date
                        answer["metadata"]["sources"].append({"doctype": plan.doctype, "name": plan.name, "fields": ["schedule_date"]})
                except (frappe.PermissionError, frappe.DoesNotExistError):
                    pass
            if date and getdate(start) <= getdate(date) <= getdate(end):
                kept.append(row)
            elif not date:
                answer["metadata"]["missing_data"].append({"section": kind, "reason": "date_unavailable"})
        part["data"] = {"records": kept}
    attendance = sections["attendance"]["data"]["records"]
    statuses_available = all(r.get("status") in ("Present", "Absent", "Leave") for r in attendance)
    counts = {key: sum(r.get("status") == key for r in attendance) for key in ("Present", "Absent", "Leave")} if statuses_available else None
    scores = [r["total_score"] for r in sections["assessments"]["data"]["records"] if r.get("maximum_score") == 9 and r.get("total_score") is not None and 0 <= r["total_score"] <= 9]
    complete = not answer["metadata"]["truncated"]
    answer["data"]["metrics"] = {"period_start": str(start), "period_end": str(end),
        "attendance_counts": counts, "submitted_attendance_records": len(attendance),
        "present_rate": round(100 * counts["Present"] / len(attendance), 2) if attendance and complete and statuses_available else None,
        "average_score_on_scale_9": round(sum(scores) / len(scores), 2) if scores and complete else None,
        "per_course_trends": tools.learning_metrics(sections["assessments"]["data"]["records"], not complete)["per_course_trends"],
        "trend": None, "attendance_denominator": "Submitted, visible attendance records in the period.",
        "history_scope": "Enrollment and transfer history are background context, not period metrics."}
    return answer


@frappe.whitelist(methods=["POST"])
def request_report(student, from_date, to_date, guardian=None):
    actor()
    require_enabled()
    check_student(student)
    start, end = getdate(from_date), getdate(to_date)
    if (end - start).days not in range(367):
        frappe.throw("Report period must be between 1 and 366 days.")
    if guardian:
        validate_recipient(student, guardian)
    with managed_write():
        doc = frappe.get_doc({"doctype": "Ling AI Progress Report", "student": student,
            "period_start": start, "period_end": end, "requested_by": actor(),
            "guardian": guardian, "status": "Queued"}).insert()
    frappe.enqueue("ling_ielts.ai.reports.generate", report=doc.name, queue="short",
                   timeout=settings()["llm_timeout"] + 45, enqueue_after_commit=True)
    return {"report": doc.name, "status": doc.status}


def owned_report(name, lock=False):
    if lock:
        frappe.db.sql("SELECT name FROM `tabLing AI Progress Report` WHERE name=%s FOR UPDATE", name)
    doc = frappe.get_doc("Ling AI Progress Report", name)
    if doc.requested_by != actor():
        frappe.throw("Report access denied.", frappe.PermissionError)
    check_student(doc.student)
    if not scope_valid(frappe.parse_json(doc.sources or "[]")):
        frappe.throw("Report source permissions have changed.", frappe.PermissionError)
    return doc


def generate(report):
    doc = owned_report(report, lock=True)
    if doc.status != "Queued":
        return
    try:
        fresh_permissions()
        require_enabled()
        facts = report_facts(doc.student, doc.period_start, doc.period_end)
        refs = facts["metadata"]["sources"]
        limits = settings()
        # Source references and repeated per-section envelopes stay on the server.
        # The model receives business facts and explicit section errors once.
        provider_facts = {"metrics": facts["data"]["metrics"],
            "sections": {name: {"data": part["data"], "error": part["error"]} for name, part in facts["data"]["sections"].items()},
            "missing_data": facts["metadata"]["missing_data"], "truncated": facts["metadata"]["truncated"]}
        messages = [{"role": "system", "content": SYSTEM + "\nViết báo cáo cho phụ huynh chỉ từ facts dưới đây. Tách dữ kiện, dữ liệu thiếu và gợi ý ôn tập."},
                    {"role": "user", "content": json.dumps(provider_facts, ensure_ascii=False, separators=(",", ":"))}]
        if byte_budget(messages, []) > limits["context_budget"]:
            raise AgentError("CONTEXT_LIMIT", "Report facts exceed context limits.")
        payload, usage = deepseek.complete(messages, [], limits, limits["max_output_tokens"])
        if payload.get("tool_calls"):
            raise AgentError("INVALID_LLM_RESPONSE", "Unexpected tool request in report generation.")
        content = final_output(payload["content"], facts)
        fresh_permissions()
        if not scope_valid(refs):
            raise AgentError("PERMISSION_DENIED", "Source access changed while generating the report.")
        doc.db_set({"status": "Ready", "content": content, "facts": frappe.as_json(facts),
            "sources": frappe.as_json(refs), "missing_data": frappe.as_json(facts["metadata"]["missing_data"]),
            "generated_at": now_datetime(), "usage": frappe.as_json(usage)})
    except AgentError as exc:
        doc.db_set({"status": "Failed", "error_code": exc.code})
    except Exception:
        doc.db_set({"status": "Failed", "error_code": "REPORT_UNAVAILABLE"})


@frappe.whitelist()
def get_report(report):
    fresh_permissions()
    doc = owned_report(report)
    return {
        "name": doc.name,
        "status": doc.status,
        "student": doc.student,
        "student_name": frappe.db.get_value("Student", doc.student, "student_name") or doc.student,
        "period_start": doc.period_start,
        "period_end": doc.period_end,
        "content": doc.content,
        "facts": frappe.parse_json(doc.facts or "{}"),
        "missing_data": frappe.parse_json(doc.missing_data or "[]"),
        "generated_at": doc.generated_at,
        "error_code": doc.error_code,
    }


def validate_recipient(student, guardian):
    from education.education.api import is_guardian_of
    doc = frappe.get_doc("Guardian", guardian)
    doc.check_permission("read")
    if not doc.user or not frappe.db.get_value("User", doc.user, "enabled") or not is_guardian_of(student, doc.user):
        frappe.throw("A linked, active guardian account is required.", frappe.PermissionError)
    return doc.user


@frappe.whitelist(methods=["POST"])
def send_report(report):
    fresh_permissions()
    doc = owned_report(report, lock=True)
    if not frappe.conf.get("ling_ai_report_email_enabled") or doc.status != "Ready" or not doc.guardian:
        frappe.throw("Report delivery is not enabled or report is not ready.")
    if not frappe.db.exists("Email Account", {"enable_outgoing": 1}):
        frappe.throw("Outgoing email is not configured.")
    recipient = validate_recipient(doc.student, doc.guardian)
    original = actor()
    try:
        frappe.set_user(recipient)
        fresh_permissions()
        check_student(doc.student)
        if not scope_valid(frappe.parse_json(doc.sources or "[]")):
            frappe.throw("The recipient is not authorized to receive all report sources.", frappe.PermissionError)
        email = frappe.db.get_value("User", recipient, "email")
    finally:
        frappe.set_user(original)
    from frappe.utils import escape_html
    frappe.sendmail(recipients=[email], subject="Ling IELTS — Learning progress report",
                    message="<pre>" + escape_html(doc.content) + "</pre>", delayed=True,
                    reference_doctype=doc.doctype, reference_name=doc.name)
    doc.db_set("status", "Delivery queued")
    return {"status": "Delivery queued"}


def scheduled_reports():
    """Explicit site configuration only. Monthly generation does not email reports."""
    if not frappe.conf.get("ling_ai_enabled") or not frappe.conf.get("ling_ai_scheduled_reports"):
        return
    original = frappe.session.user
    end = add_days(get_first_day(getdate()), -1)
    start = get_first_day(end)
    try:
        for entry in frappe.conf.ling_ai_scheduled_reports[:100]:
            try:
                frappe.set_user(entry["requested_by"])
                fresh_permissions()
                if not frappe.db.exists("Ling AI Progress Report", {"student": entry["student"], "requested_by": actor(), "period_start": start, "period_end": end}):
                    request_report(entry["student"], start, end, entry.get("guardian"))
                    frappe.db.commit()
            except Exception:
                frappe.db.rollback()
    finally:
        frappe.set_user(original)


def expire_stale_reports():
    """Mark queued AI artifacts failed if their worker timed out or was lost."""
    from datetime import timedelta
    cutoff = now_datetime() - timedelta(seconds=settings()["llm_timeout"] + 180)
    for row in frappe.get_all("Ling AI Progress Report", filters={"status": "Queued", "modified": ["<", cutoff]}, pluck="name", limit=1000):
        frappe.db.sql("SELECT name FROM `tabLing AI Progress Report` WHERE name=%s FOR UPDATE", row)
        doc = frappe.get_doc("Ling AI Progress Report", row)
        if doc.status == "Queued" and doc.modified < cutoff:
            frappe.db.set_value(doc.doctype, row, {"status": "Failed", "error_code": "REPORT_TIMEOUT"})
