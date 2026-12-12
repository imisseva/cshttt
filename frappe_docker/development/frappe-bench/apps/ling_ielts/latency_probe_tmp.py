import json
import time
import uuid

import frappe
from rq.job import Job
from rq.registry import FinishedJobRegistry, StartedJobRegistry, FailedJobRegistry

frappe.init(site="school.localhost", sites_path="/workspace/development/frappe-bench/sites")
frappe.connect()
session = None
probe_user = None
try:
    from ling_ielts.api import ai
    from ling_ielts.ai.config import settings, provider_settings
    from ling_ielts.ai import agent
    from frappe.utils.background_jobs import get_queue

    limits = settings()
    provider = provider_settings()
    print("effective_llm_timeout_s=", limits["llm_timeout"], "provider_enabled=", provider["enabled"], "api_key_present=", bool(provider["api_key"]), flush=True)
    if limits["llm_timeout"] != 30 or not provider["enabled"] or not provider["api_key"]:
        raise RuntimeError("Runtime config/provider is not ready for the probe")

    frappe.set_user("Administrator")
    probe_user = "latency-probe-" + uuid.uuid4().hex[:16] + "@example.test"
    user = frappe.get_doc({"doctype": "User", "email": probe_user, "first_name": "Latency Probe",
        "user_type": "System User", "enabled": 1, "send_welcome_email": 0,
        "roles": [{"role": "Student"}]})
    user.insert(ignore_permissions=True)
    frappe.db.commit()
    frappe.set_user(probe_user)
    identity = json.loads(agent.identity_context().split(": ", 1)[1])
    counts = {key: len(identity.get(key, [])) for key in ("my_students", "guardian_students", "my_instructors")}
    print("identity_context_record_counts=", counts, flush=True)
    if any(counts.values()):
        raise RuntimeError("Identity context was not empty")

    q = get_queue("short")
    before_ids = set(FinishedJobRegistry(queue=q).get_job_ids()) | set(StartedJobRegistry(queue=q).get_job_ids()) | set(FailedJobRegistry(queue=q).get_job_ids())
    request_started = time.perf_counter()
    session = ai.create_session("AI timeout 30s probe")
    frappe.db.commit()
    created = time.perf_counter()
    request_id = "latency-" + uuid.uuid4().hex[:20]
    sent = ai.send_message(session=session["session"],
        message="Hãy xác nhận trong một câu ngắn rằng bạn đã nhận được yêu cầu chẩn đoán.",
        request_id=request_id)
    frappe.db.commit()
    accepted = time.perf_counter()
    print("create_session_ms=", round((created-request_started)*1000, 1), "send_enqueue_ms=", round((accepted-created)*1000, 1), flush=True)

    deadline = time.monotonic() + 210
    state = None
    while time.monotonic() < deadline:
        state = ai.get_session(session["session"])
        frappe.db.commit()
        if state["status"] != "running":
            break
        time.sleep(0.25)
    finished = time.perf_counter()
    print("status=", state.get("status") if state else "unknown", "error_code=", (state.get("error") or {}).get("code") if state else None,
          "server_elapsed_s=", round(finished-accepted, 2), "usage=", state.get("usage", {}) if state else {}, flush=True)
    rows = ai.get_history(session["session"], limit=20)
    frappe.db.commit()
    answer = next((r["message"].get("content") for r in rows if r.get("message", {}).get("role")=="assistant" and r.get("message", {}).get("content")), None)
    print("assistant_answer=", repr(answer), flush=True)

    after_ids = set(FinishedJobRegistry(queue=q).get_job_ids()) | set(StartedJobRegistry(queue=q).get_job_ids()) | set(FailedJobRegistry(queue=q).get_job_ids())
    matched = False
    for jid in after_ids - before_ids:
        try:
            job = Job.fetch(jid, connection=q.connection)
            if (job.func_name or "").endswith("frappe.utils.background_jobs.execute_job") and sent["turn_id"] in repr(job.kwargs):
                print("rq_status=", job.get_status(refresh=True), flush=True)
                enq, start, end = job.enqueued_at, job.started_at, job.ended_at
                if enq and start: print("rq_queue_wait_s=", round((start-enq).total_seconds(), 2), flush=True)
                if start and end: print("rq_execution_s=", round((end-start).total_seconds(), 2), flush=True)
                if enq and end: print("rq_total_s=", round((end-enq).total_seconds(), 2), flush=True)
                matched = True
                break
        except Exception:
            pass
    print("rq_timing_found=", matched, flush=True)
finally:
    try:
        if probe_user and session:
            frappe.set_user(probe_user)
            ai.delete_session(session["session"])
            frappe.db.commit()
            print("probe_session_cleanup=done", flush=True)
        if probe_user and frappe.db.exists("User", probe_user):
            frappe.set_user("Administrator")
            frappe.delete_doc("User", probe_user, ignore_permissions=True, force=True)
            frappe.db.commit()
            print("probe_user_cleanup=done", flush=True)
    except Exception as exc:
        frappe.db.rollback()
        print("probe_cleanup=failed", type(exc).__name__, flush=True)
    frappe.destroy()
