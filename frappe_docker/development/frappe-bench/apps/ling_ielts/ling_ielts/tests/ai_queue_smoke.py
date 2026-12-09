"""Optional real-RQ smoke test. Writes only temporary AI records and cleans them up.

Run in bench/sites using bench Python. No provider calls, emails or business writes.
"""
import json
import subprocess
import time
from unittest.mock import patch

import frappe
from rq.job import Job

from ling_ielts.ai import agent, storage, security
from ling_ielts.api import ai as api


def timed_read(session, turn, call):
    started = time.time()
    time.sleep(5)
    answer = agent.tool_job(session, turn, call)
    answer["metadata"]["test_started_at"] = started
    answer["metadata"]["test_finished_at"] = time.time()
    return answer


def run():
    from frappe.utils.background_jobs import get_queue, create_job_id
    session = None
    processes = []
    enqueue = frappe.enqueue
    try:
        frappe.set_user("Administrator")
        student = frappe.db.get_value("Student", {"student_email_id": "demo.hocviena@ling-ielts.test"}, "name")
        session = api.create_session("AI real RQ smoke - temporary")["session"]
        with patch.dict(frappe.local.conf, {"ling_ai_enabled": 1}), patch.object(frappe, "enqueue"):
            turn = api.send_message(session, "RQ controlled smoke", "rq-smoke-request")["turn_id"]
        frappe.db.commit()
        calls = [{"id": "smoke-" + str(i), "type": "function", "function": {"name": name, "arguments": json.dumps({"student": student})}}
                 for i, name in enumerate(["get_assessment_results", "get_student_attendance_summary"])]

        def test_enqueue(method, **kwargs):
            kwargs["queue"] = "long"
            return enqueue("ling_ielts.tests.ai_queue_smoke.timed_read", **kwargs)

        with patch.dict(frappe.local.conf, {"ling_ai_enabled": 1}), patch.object(frappe, "enqueue", side_effect=test_enqueue), patch.object(agent.deepseek, "complete", return_value=({"role": "assistant", "content": None, "tool_calls": calls}, {"input_tokens": 10, "output_tokens": 10})):
            agent.run_turn(session, turn)
            frappe.db.commit()
        run_state = storage.state(security.own_session(session))
        job_ids = [row["job_id"] for row in run_state["jobs"]]
        frappe.db.rollback()
        for index in range(2):
            stream = open(f"/tmp/ling-ai-worker-{index}.log", "w")
            processes.append(subprocess.Popen(["/home/frappe/.local/bin/bench", "worker", "--queue", "long", "--burst"], stdout=stream, stderr=subprocess.STDOUT))
            stream.close()
        connection = get_queue("long").connection
        deadline = time.time() + 45
        while time.time() < deadline:
            jobs = [Job.fetch(create_job_id(name), connection=connection) for name in job_ids]
            if all(job.get_status(refresh=True) in ("finished", "failed") for job in jobs):
                break
            time.sleep(0.3)
        assert all(job.get_status(refresh=True) == "finished" for job in jobs), "RQ tool jobs did not finish"
        values = [job.return_value() for job in jobs]
        assert all(v["success"] for v in values), "Tool result failed"
        begin = max(v["metadata"]["test_started_at"] for v in values)
        end = min(v["metadata"]["test_finished_at"] for v in values)
        assert begin < end, "Tool worker execution did not overlap"
        frappe.db.rollback()
        with patch.dict(frappe.local.conf, {"ling_ai_enabled": 1}), patch.object(agent.deepseek, "complete", return_value=({"role": "assistant", "content": "Đã tổng hợp dữ kiện từ hai công cụ."}, {"input_tokens": 10, "output_tokens": 10})):
            agent.run_turn(session, turn)
            frappe.db.commit()
        assert api.get_session(session)["status"] == "completed"
        assert [r["message"].get("tool_call_id") for r in api.get_history(session) if r["message"]["role"] == "tool"] == ["smoke-0", "smoke-1"]
        print("PASS real RQ: two isolated workers overlapped; callbacks, result merge and final answer completed.")
    finally:
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)
        if session:
            frappe.db.rollback()
            frappe.set_user("Administrator")
            doc = security.own_session(session, lock=True)
            storage.save_state(doc, {"status": "completed"})
            api.delete_session(session)
            frappe.db.commit()
        print("Temporary AI records cleaned up.")


if __name__ == "__main__":
    frappe.init(site="school.localhost"); frappe.connect()
    try:
        run()
    finally:
        frappe.destroy()
