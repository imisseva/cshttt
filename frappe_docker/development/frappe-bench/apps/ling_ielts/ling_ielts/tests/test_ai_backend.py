"""AI regression suite using real Frappe records, rollback and a mocked LLM.

Run with bench's Python from sites. No external requests; all fixtures roll back.
"""
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe
from ling_ielts.api import ai as api
from ling_ielts.ai import agent, config, contracts, deepseek, reports, security, storage, tools


class AIBackendTests(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.savepoint("ai_test")
        self.config = patch.dict(frappe.local.conf, {"ling_ai_enabled": 1, "ling_ai_api_key": "unit-test-placeholder"})
        self.config.start()
        self.student = frappe.db.get_value("Student", {"student_email_id": "demo.hocviena@ling-ielts.test"}, "name")
        self.assertTrue(self.student, "Prepare the DEMO fixtures first.")
        self.session = api.create_session("AI test rollback")["session"]

    def tearDown(self):
        self.config.stop()
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="ai_test")
        frappe.clear_messages()

    def begin(self, text="Cho xem kết quả học tập", request_id="test-request-001"):
        with patch.object(frappe, "enqueue"):
            return api.send_message(self.session, text, request_id)

    def run_llm(self, turn, payload):
        with patch.object(deepseek, "complete", return_value=(payload, {"input_tokens": 100, "output_tokens": 20})), patch.object(frappe, "enqueue") as enqueue:
            agent.run_turn(self.session, turn)
        return enqueue

    def test_session_isolation_and_resume(self):
        self.assertEqual(api.get_session(self.session)["status"], "idle")
        frappe.set_user("demo.giaoviena@ling-ielts.test")
        for fn in [lambda: api.get_session(self.session), lambda: api.get_history(self.session),
                   lambda: api.rename_session(self.session, "forged"), lambda: api.delete_session(self.session)]:
            with self.assertRaises(frappe.PermissionError): fn()
        own = api.create_session("Teacher session")["session"]
        self.assertIn(own, [r.name for r in api.list_sessions()])
        self.assertNotIn(self.session, [r.name for r in api.list_sessions()])
        frappe.set_user("Administrator")
        self.assertEqual(api.get_session(self.session)["name"], self.session)

    def test_guest_is_rejected(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.AuthenticationError): api.create_session()

    def test_direct_rest_write_is_blocked(self):
        doc = frappe.get_doc("Ling AI Chat Session", self.session)
        doc.title = "forged"
        with self.assertRaises(frappe.PermissionError): doc.save()

    def test_rename_and_delete(self):
        self.assertEqual(api.rename_session(self.session, "Renamed")["title"], "Renamed")
        storage.append(self.session, "turn", 0, {"role": "user", "content": "hello"})
        self.assertEqual(api.delete_session(self.session), {"deleted": True})
        self.assertFalse(frappe.db.exists("Ling AI Chat Message", {"session": self.session}))

    def test_request_idempotency_and_active_turn(self):
        a = self.begin()
        self.assertTrue(self.begin()["duplicate"])
        with self.assertRaises(frappe.ValidationError): self.begin("different body")
        with self.assertRaises(frappe.ValidationError): self.begin(request_id="another-request")
        self.assertEqual(len(api.get_history(self.session)), 1)
        self.assertEqual(a["turn_id"], api.get_session(self.session)["turn_id"])

    def test_valid_tools_and_schema(self):
        for name in ("get_student_profile", "get_assessment_results", "get_student_attendance_summary", "get_level_history", "get_student_fee_summary"):
            with self.subTest(name=name):
                answer = tools.execute(name, {"student": self.student})
                self.assertTrue(answer["success"], answer)
                contracts.validate_result(answer)

    def test_unknown_invalid_and_identity_injection(self):
        self.assertEqual(tools.execute("execute_sql", {})["error"]["code"], "UNREGISTERED_TOOL")
        for args in ({}, {"student": self.student, "user": "Administrator"}, {"student": 12}):
            self.assertEqual(tools.execute("get_student_profile", args)["error"]["code"], "INVALID_ARGUMENTS")

    def test_unauthorized_student(self):
        frappe.set_user("demo.hocviena@ling-ielts.test")
        other = frappe.db.get_value("Student", {"name": ["!=", self.student]}, "name")
        self.assertTrue(other)
        answer = tools.execute("get_student_profile", {"student": other})
        self.assertFalse(answer["success"])
        self.assertEqual(answer["error"]["code"], "PERMISSION_DENIED")

    def test_permission_change_blocks_execution(self):
        self.assertIn("get_student_profile", tools.available())
        with patch.object(frappe, "has_permission", return_value=False):
            answer = tools.execute("get_student_profile", {"student": self.student})
        self.assertEqual(answer["error"]["code"], "PERMISSION_DENIED")

    def test_history_redacts_entire_turn_on_revocation(self):
        refs = [{"doctype": "Student", "name": self.student}]
        storage.append(self.session, "first", 0, {"role": "user", "content": "scores"})
        storage.append(self.session, "first", 1, {"role": "assistant", "content": "sensitive"}, refs)
        with patch.object(storage, "scope_valid", side_effect=lambda r: not r):
            rows = api.get_history(self.session)
        self.assertTrue(all(r["redacted"] for r in rows))
        self.assertEqual(frappe.db.count("Ling AI Chat Message", {"session": self.session}), 2)

    def test_context_trims_whole_old_turn_not_database(self):
        storage.append(self.session, "first", 0, {"role": "user", "content": "old"})
        storage.append(self.session, "first", 1, {"role": "assistant", "content": "old reply"})
        storage.append(self.session, "new", 0, {"role": "user", "content": "new"})
        limits = config.settings(); limits["history_messages"] = 1
        context = storage.build_context(self.session, "system", [], limits, "new")
        self.assertEqual(context[-1]["content"], "new")
        self.assertEqual(len(api.get_history(self.session)), 3)

    def test_context_preserves_calls_and_results(self):
        call = {"id": "call-1", "type": "function", "function": {"name": "get_student_profile", "arguments": "{}"}}
        for seq, payload in enumerate([{"role": "user", "content": "hi"}, {"role": "assistant", "content": None, "tool_calls": [call]}, {"role": "tool", "tool_call_id": "call-1", "content": "{}"}, {"role": "assistant", "content": "reply"}]):
            storage.append(self.session, "turn", seq, payload)
        self.assertEqual(len(storage.build_context(self.session, "system", [], config.settings(), "turn")), 5)
        limits=config.settings();limits["history_messages"]=2
        with self.assertRaises(contracts.AgentError): storage.build_context(self.session, "system", [], limits, "turn")

    def test_simple_agent_answer_and_limit(self):
        turn = self.begin()["turn_id"]
        self.run_llm(turn, {"role": "assistant", "content": "Xin chào."})
        self.assertEqual(api.get_session(self.session)["status"], "completed")
        self.assertEqual(api.get_history(self.session)[-1]["message"]["content"], "Xin chào.")
        turn = self.begin(request_id="second-request")["turn_id"]
        doc = security.own_session(self.session)
        run=storage.state(doc);run["rounds"]=config.settings()["max_rounds"];storage.save_state(doc,run)
        agent.run_turn(self.session,turn)
        self.assertEqual(api.get_session(self.session)["error"]["code"], "EXECUTION_LIMIT")

    def test_multi_tool_calls_fanout_then_followup(self):
        turn=self.begin()["turn_id"]
        calls=[{"id":"call-"+str(i),"type":"function","function":{"name":name,"arguments":json.dumps({"student":self.student})}} for i,name in enumerate(["get_assessment_results","get_student_attendance_summary"])]
        enqueued=self.run_llm(turn,{"role":"assistant","content":None,"tool_calls":calls})
        self.assertEqual(enqueued.call_count,2)
        run=storage.state(security.own_session(self.session))
        values={x["job_id"]:agent.tool_job(self.session,turn,x["call"]) for x in run["jobs"]}
        def fetch(job_id,connection):return SimpleNamespace(get_status=lambda refresh:"finished",return_value=lambda:values[job_id.split("||")[-1]])
        with patch.object(agent.Job,"fetch",side_effect=fetch): self.run_llm(turn,{"role":"assistant","content":"Dữ liệu đã được tổng hợp."})
        rows=api.get_history(self.session)
        self.assertEqual([r["message"].get("tool_call_id") for r in rows if r["message"]["role"]=="tool"],["call-0","call-1"])
        self.assertEqual(api.get_session(self.session)["status"],"completed")

    def test_api_errors_are_sanitized(self):
        from openai import APITimeoutError, APIConnectionError
        import httpx
        request=httpx.Request("POST","https://api.deepseek.com/chat/completions")
        for error,code in [(APITimeoutError(request=request),"LLM_TIMEOUT"),(APIConnectionError(request=request),"LLM_FAILURE")]:
            with self.subTest(code=code),patch("openai.OpenAI") as client:
                client.return_value.__enter__.return_value.chat.completions.create.side_effect=error
                with self.assertRaises(contracts.AgentError) as raised:deepseek.complete([{"role":"user","content":"hi"}],[],config.settings(),100)
                self.assertEqual(raised.exception.code,code)
                self.assertNotIn("unit-test-placeholder",str(raised.exception))

    def test_sdk_tool_response_and_unexpected_response(self):
        from openai.types.chat import ChatCompletion
        response=ChatCompletion.model_validate({"id":"test","created":1,"model":"deepseek-flash","object":"chat.completion","choices":[{"index":0,"finish_reason":"tool_calls","message":{"role":"assistant","content":None,"tool_calls":[{"id":"c1","type":"function","function":{"name":"get_student_profile","arguments":"{}"}}]}}],"usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}})
        with patch("openai.OpenAI") as client:
            client.return_value.__enter__.return_value.chat.completions.create.return_value=response
            payload,usage=deepseek.complete([],[],config.settings(),100)
            self.assertEqual(payload["tool_calls"][0]["id"],"c1")
            self.assertEqual(usage["output_tokens"],5)
            response.choices=[]
            with self.assertRaises(contracts.AgentError):deepseek.complete([],[],config.settings(),100)

    def test_missing_empty_failure_are_distinct(self):
        def error():raise frappe.DoesNotExistError()
        self.assertEqual(tools.safe_call(error,{})["error"]["code"],"NOT_FOUND")
        self.assertEqual(tools.safe_call(lambda:contracts.result({"records":[]}),{})["data"],{"records":[]})
        self.assertEqual(tools.safe_call(lambda:{}, {})["error"]["code"],"INVALID_RESULT")

    def test_partial_progress(self):
        original=tools.student_data
        def section(kind,student):
            if kind=="assessment":raise frappe.PermissionError()
            return original(kind,student)
        with patch.object(tools,"student_data",side_effect=section):answer=tools.progress(self.student)
        self.assertTrue(answer["success"])
        self.assertFalse(answer["data"]["sections"]["assessments"]["success"])
        self.assertTrue(answer["data"]["sections"]["profile"]["success"])

    def test_reports_period_sources_and_no_fabrication(self):
        facts=reports.report_facts(self.student,"2026-11-01","2026-12-01")
        self.assertIn("metrics",facts["data"])
        self.assertIsNone(facts["data"]["metrics"]["trend"])
        with self.assertRaises(contracts.AgentError):agent.final_output("Học viên đạt 8.5.",{"score":6})
        self.assertEqual(agent.final_output("Điểm 6.",{"score":6}),"Điểm 6.")

    def test_report_generation_and_access(self):
        with patch.object(frappe,"enqueue"):r=reports.request_report(self.student,"2026-11-01","2026-12-01")
        with patch.object(deepseek,"complete",return_value=({"role":"assistant","content":"Báo cáo ghi nhận các dữ kiện hiện có và giới hạn dữ liệu."},{"input_tokens":100,"output_tokens":20})):
            reports.generate(r["report"])
        self.assertEqual(reports.get_report(r["report"])["status"],"Ready")
        frappe.set_user("demo.giaoviena@ling-ielts.test")
        with self.assertRaises(frappe.PermissionError):reports.get_report(r["report"])

    def test_expired_turn_closes_pending_calls(self):
        turn=self.begin()["turn_id"]
        call={"id":"late-call","type":"function","function":{"name":"get_student_profile","arguments":json.dumps({"student":self.student})}}
        self.run_llm(turn,{"role":"assistant","content":None,"tool_calls":[call]})
        doc=security.own_session(self.session);run=storage.state(doc);run["deadline"]=time.time()-1;storage.save_state(doc,run)
        agent.run_turn(self.session,turn)
        self.assertEqual(api.get_session(self.session)["error"]["code"],"TURN_TIMEOUT")
        self.assertEqual(api.get_history(self.session)[-2]["message"]["tool_call_id"],"late-call")

    def test_metrics_only_compare_compatible_dated_scores(self):
        rows=[{"course":"Listening","assessment_kind":"Tuần","assessment_date":"2026-11-01","maximum_score":9,"total_score":5.5},
              {"course":"Listening","assessment_kind":"Tuần","assessment_date":"2026-11-08","maximum_score":9,"total_score":6},
              {"course":"Reading","assessment_kind":"Tuần","assessment_date":"2026-11-08","maximum_score":100,"total_score":80}]
        metrics=tools.learning_metrics(rows)
        self.assertEqual(metrics["per_course_trends"][0]["score_change"],0.5)
        self.assertEqual(metrics["average_score_on_scale_9"],5.75)
        self.assertEqual(tools.learning_metrics(rows,True)["per_course_trends"],[])
        self.assertIsNone(tools.learning_metrics(rows,True)["average_score_on_scale_9"])

    def test_expired_turn_preserves_completed_tool_results(self):
        turn = self.begin()["turn_id"]
        calls = [{"id": "deadline-" + str(i), "type": "function", "function": {
            "name": "get_student_profile", "arguments": json.dumps({"student": self.student})
        }} for i in range(2)]
        self.run_llm(turn, {"role": "assistant", "content": None, "tool_calls": calls})
        doc = security.own_session(self.session)
        run = storage.state(doc)
        first = run["jobs"][0]["job_id"]
        run["deadline"] = time.time() - 1
        storage.save_state(doc, run)

        def fetch(job_id, connection):
            if job_id.endswith(first):
                return SimpleNamespace(get_status=lambda refresh: "finished", return_value=lambda:
                    tools.execute("get_student_profile", {"student": self.student}))
            return SimpleNamespace(get_status=lambda refresh: "started")

        with patch.object(agent.Job, "fetch", side_effect=fetch):
            agent.run_turn(self.session, turn)
        outputs = [frappe.parse_json(row["message"]["content"]) for row in api.get_history(self.session)
                   if row["message"]["role"] == "tool"]
        self.assertTrue(outputs[0]["success"])
        self.assertEqual(outputs[1]["error"]["code"], "TOOL_TIMEOUT")
        self.assertEqual(api.get_session(self.session)["error"]["code"], "TURN_TIMEOUT")

    def test_report_watchdog_only_expires_stale_queued_reports(self):
        from frappe.utils import add_to_date, now_datetime
        with patch.object(frappe, "enqueue"):
            old = reports.request_report(self.student, "2026-11-01", "2026-12-01")["report"]
            recent = reports.request_report(self.student, "2026-11-02", "2026-12-01")["report"]
        frappe.db.set_value("Ling AI Progress Report", old, "modified",
                            add_to_date(now_datetime(), minutes=-30), update_modified=False)
        reports.expire_stale_reports()
        self.assertEqual(reports.get_report(old)["status"], "Failed")
        self.assertEqual(frappe.db.get_value("Ling AI Progress Report", old, "error_code"), "REPORT_TIMEOUT")
        self.assertEqual(reports.get_report(recent)["status"], "Queued")

    def test_tool_failure_batch_preserves_successful_result(self):
        turn=self.begin()["turn_id"]
        calls=[{"id":"partial-"+str(i),"type":"function","function":{"name":"get_student_profile","arguments":json.dumps({"student":self.student})}} for i in range(2)]
        self.run_llm(turn,{"role":"assistant","content":None,"tool_calls":calls})
        run=storage.state(security.own_session(self.session))
        first=run["jobs"][0]["job_id"]
        def fetch(job_id,connection):
            if job_id.endswith(first):return SimpleNamespace(get_status=lambda refresh:"finished",return_value=lambda:tools.execute("get_student_profile",{"student":self.student}))
            return SimpleNamespace(get_status=lambda refresh:"failed")
        with patch.object(agent.Job,"fetch",side_effect=fetch):self.run_llm(turn,{"role":"assistant","content":"Một phần dữ liệu chưa lấy được."})
        outputs=[frappe.parse_json(r["message"]["content"]) for r in api.get_history(self.session) if r["message"]["role"]=="tool"]
        self.assertTrue(outputs[0]["success"])
        self.assertEqual(outputs[1]["error"]["code"],"TOOL_TIMEOUT")

    def test_callback_result_is_read_before_rq_finished_status(self):
        from frappe.utils.background_jobs import create_job_id
        turn=self.begin()["turn_id"]
        call={"id":"callback","type":"function","function":{"name":"get_student_profile","arguments":json.dumps({"student":self.student})}}
        self.run_llm(turn,{"role":"assistant","content":None,"tool_calls":[call]})
        run=storage.state(security.own_session(self.session))
        key="ling-ai-result:"+create_job_id(run["jobs"][0]["job_id"])
        try:
            frappe.cache.set_value(key,tools.execute("get_student_profile",{"student":self.student}),expires_in_sec=60)
            with patch.object(agent.Job,"fetch",side_effect=AssertionError("RQ status should not be needed")):
                self.run_llm(turn,{"role":"assistant","content":"Đã lấy hồ sơ."})
            self.assertEqual(api.get_session(self.session)["status"],"completed")
        finally:frappe.cache.delete_value(key)

    def test_history_pagination_and_independent_sessions(self):
        other=api.create_session("Independent")["session"]
        for i in range(5):storage.append(self.session,"page-"+str(i),0,{"role":"user","content":"message "+str(i)})
        storage.append(other,"other",0,{"role":"user","content":"separate"})
        page=api.get_history(self.session,start=3,limit=1)
        self.assertEqual(page[0]["message"]["content"],"message 3")
        self.assertEqual(api.get_history(other)[0]["message"]["content"],"separate")

    def test_synthetic_provider_check_uses_no_erp_data(self):
        first={"role":"assistant","content":None,"tool_calls":[{"id":"probe","type":"function","function":{"name":"echo_test","arguments":"{\"value\":\"ping\"}"}}]}
        with patch.object(deepseek,"complete",side_effect=[(first,{"input_tokens":10,"output_tokens":5}),({"role":"assistant","content":"pong"},{"input_tokens":10,"output_tokens":5})]) as mock:
            self.assertTrue(api.check_provider()["success"])
            self.assertNotIn(self.student,json.dumps(mock.call_args_list,default=str))

    def test_guardian_link_is_verified_from_native_relationship(self):
        user="demo.giaovienb@ling-ielts.test"
        other=frappe.db.get_value("Student",{"name":["!=",self.student]},"name")
        guardian=frappe.get_doc({"doctype":"Guardian","guardian_name":"AI test guardian rollback","user":user,"email_address":user}).insert()
        student=frappe.get_doc("Student",other)
        student.append("guardians",{"guardian":guardian.name,"guardian_name":guardian.guardian_name,"relation":"Father"})
        student.save()
        frappe.set_user(user)
        self.assertEqual(security.check_student(other).name,other)
        self.assertIn(other,json.loads(agent.identity_context().split(": ",1)[1])["guardian_students"])

    def test_dependent_tool_request_waits_for_prior_result(self):
        turn=self.begin()["turn_id"]
        first={"id":"find-profile","type":"function","function":{"name":"get_student_profile","arguments":json.dumps({"student":self.student})}}
        self.run_llm(turn,{"role":"assistant","content":None,"tool_calls":[first]})
        value=tools.execute("get_student_profile",{"student":self.student})
        next_call={"id":"then-scores","type":"function","function":{"name":"get_assessment_results","arguments":json.dumps({"student":value["data"]["records"][0]["name"]})}}
        with patch.object(agent.Job,"fetch",return_value=SimpleNamespace(get_status=lambda refresh:"finished",return_value=lambda:value)):
            next_jobs=self.run_llm(turn,{"role":"assistant","content":None,"tool_calls":[next_call]})
        self.assertEqual(next_jobs.call_count,1)
        stored=api.get_history(self.session)
        self.assertEqual(stored[-2]["message"]["tool_call_id"],"find-profile")
        self.assertEqual(stored[-1]["message"]["tool_calls"][0]["id"],"then-scores")


if __name__ == "__main__":
    frappe.init(site="school.localhost");frappe.connect()
    try:unittest.main(verbosity=2)
    finally:frappe.db.rollback();frappe.destroy()
