"""Chat UI API contracts on real role accounts; provider calls are mocked."""
import unittest
from unittest.mock import patch
import frappe
from ling_ielts.api import ai, assistant
from ling_ielts.ai import agent, deepseek, storage


class AIChatUiTests(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.savepoint("chat_ui_test")
        self.guardian = "chat.guardian.scope@ling-ielts.test"
        if not frappe.db.exists("User", self.guardian):
            frappe.get_doc({"doctype": "User", "email": self.guardian, "first_name": "Chat scope test",
                "send_welcome_email": 0, "user_type": "Website User", "roles": [{"role": "Guardian"}]}).insert(ignore_permissions=True)

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="chat_ui_test")
        frappe.clear_cache(user=self.guardian)
        frappe.clear_messages()

    def test_all_personas_can_create_and_read_own_chat(self):
        accounts = [("Administrator", "manager"), ("demo.quanly@ling-ielts.test", "manager"),
            ("demo.giaoviena@ling-ielts.test", "teacher"), ("demo.hocviena@ling-ielts.test", "student"), (self.guardian, "guardian")]
        for user, kind in accounts:
            frappe.set_user(user)
            boot = assistant.bootstrap()
            self.assertEqual(boot["persona"], kind)
            self.assertNotIn("api_key", boot)
            session = ai.create_session("Kiểm tra hội thoại riêng")["session"]
            self.assertEqual(ai.get_session(session)["name"], session)
            self.assertIn(session, [r.name for r in ai.list_sessions()])
            storage.append(session, "test", 0, {"role": "user", "content": "Xin chào"})
            self.assertEqual(ai.get_history(session, recent=1)[0]["message"]["content"], "Xin chào")

    def test_teacher_cannot_open_another_persons_thread(self):
        session = ai.create_session("Private admin thread")["session"]
        frappe.set_user("demo.giaoviena@ling-ielts.test")
        self.assertNotIn(session, [r.name for r in ai.list_sessions()])
        with self.assertRaises(frappe.PermissionError):
            ai.get_history(session, recent=1)

    def test_recent_history_returns_latest_messages_in_order(self):
        session = ai.create_session()["session"]
        for index in range(4):
            storage.append(session, "test", index, {"role": "user", "content": str(index)})
        self.assertEqual([r["message"]["content"] for r in ai.get_history(session, limit=2, recent=1)], ["2", "3"])

    def test_non_admin_cannot_read_ai_settings(self):
        for user in ("demo.quanly@ling-ielts.test", "demo.giaoviena@ling-ielts.test", "demo.hocviena@ling-ielts.test", self.guardian):
            frappe.set_user(user)
            self.assertFalse(frappe.has_permission("Ling AI Settings", "read"))
            self.assertFalse(assistant.bootstrap()["can_configure"])

    def test_message_to_answer_contract_with_mock_provider(self):
        frappe.set_user("demo.hocviena@ling-ielts.test")
        session = ai.create_session()["session"]
        with patch.dict(frappe.local.conf, {"ling_ai_enabled": 1}), patch.object(frappe, "enqueue"):
            turn = ai.send_message(session, "Xin chào", "chat-ui-request-001")["turn_id"]
            with patch.object(deepseek, "complete", return_value=({"role": "assistant", "content": "Chào bạn, tôi có thể hỗ trợ tra cứu việc học theo quyền của bạn."}, {"input_tokens": 10, "output_tokens": 10})):
                agent.run_turn(session, turn)
            self.assertEqual(ai.get_session(session)["status"], "completed")
            self.assertEqual([row["message"]["role"] for row in ai.get_history(session)], ["user", "assistant"])

    def test_guest_cannot_bootstrap_chat(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.AuthenticationError):
            assistant.bootstrap()


def run():
    from ling_ielts.tests.test_ai_backend import AIBackendTests
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(AIChatUiTests),
                               unittest.defaultTestLoader.loadTestsFromTestCase(AIBackendTests)])
    result = unittest.TestResult()
    suite.run(result)
    if not result.wasSuccessful():
        raise AssertionError(str(result.errors + result.failures))
    return {"passed": result.testsRun, "provider": "mocked; no external requests", "data": "rolled back"}
