from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from ling_ielts.ai import storage


class RecoveryTests(TestCase):
    def test_failed_turns_excluded_but_good_turns_retained(self):
        user = {"role": "user", "content": "question"}
        reply = {"role": "assistant", "content": "answer"}
        rows = []
        for turn, items in [
            ("ok", [user, reply]),
            ("old", [user, dict(reply, content="The language service is unavailable.")]),
            ("failed", [user, dict(reply, ling_error="LLM_TIMEOUT")]),
            ("hidden", [None, None]),
            ("retry", [user]),
        ]:
            rows.extend((SimpleNamespace(turn_id=turn, sequence=i), item) for i, item in enumerate(items))
        with patch.object(storage, "history", return_value=rows):
            messages = storage.build_context("s", "system", [], {"history_messages": 20, "context_budget": 16000}, "retry")
        self.assertEqual(messages[1:], [user, reply, user])

    def test_dangling_and_duplicate_tool_results_are_rejected(self):
        user = {"role": "user", "content": "question"}
        call = {"role": "assistant", "tool_calls": [{"id": "a"}, {"id": "b"}]}
        a = {"role": "tool", "tool_call_id": "a", "content": "{}"}
        b = dict(a, tool_call_id="b")
        answer = {"role": "assistant", "content": "ok"}
        self.assertFalse(storage.replayable([user, call, a, answer]))
        self.assertFalse(storage.replayable([user, call, a, a, answer]))
        self.assertFalse(storage.replayable([user, call, b, a]))
        self.assertTrue(storage.replayable([user, call, b, a, answer]))
