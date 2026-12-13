"""Authenticated backend API. Identity always comes from the Frappe session."""
import hashlib
import re
import time
import uuid

import frappe

from ling_ielts.ai.config import settings, require_enabled
from ling_ielts.ai.security import actor, own_session, fresh_permissions
from ling_ielts.ai.storage import append, history, managed_write, save_state, state


def _text(value, size):
    if not isinstance(value, str) or not value.strip() or len(value) > size:
        frappe.throw("Invalid text length.")
    return value.strip()


@frappe.whitelist(methods=["POST"])
def create_session(title="New conversation"):
    user = actor()
    with managed_write():
        doc = frappe.get_doc({"doctype": "Ling AI Chat Session", "title": _text(title, 140), "user": user}).insert()
    return {"session": doc.name, "title": doc.title}


@frappe.whitelist()
def list_sessions(start=0, limit=20):
    user = actor()
    return frappe.get_list("Ling AI Chat Session", filters={"user": user}, fields=["name", "title", "modified"],
                           start=max(0, int(start)), limit=min(100, max(1, int(limit))), order_by="modified desc")


@frappe.whitelist()
def get_session(session):
    doc = own_session(session)
    run = state(doc)
    return {"name": doc.name, "title": doc.title, "status": run.get("status", "idle"),
            "turn_id": run.get("turn_id"), "error": run.get("error"), "usage": run.get("usage", {})}


@frappe.whitelist()
def get_partial(session):
    """Return the answer tokens streamed so far for the active turn."""
    doc = own_session(session)
    run = state(doc)
    partial = frappe.cache.get_value("ling-ai-partial:" + session)
    if isinstance(partial, str):
        partial = frappe.parse_json(partial) or {}
    text = partial.get("text") if isinstance(partial, dict) else ""
    return {"status": run.get("status", "idle"), "turn_id": run.get("turn_id"), "text": text or ""}


@frappe.whitelist()
def get_history(session, start=0, limit=50, recent=0):
    from ling_ielts.ai.storage import ERROR_TEXT, failure_code
    fresh_permissions()
    start, limit = max(0, int(start)), min(100, max(1, int(limit)))
    from frappe.utils import cint
    rows = history(session, start=start, limit=limit, recent=bool(cint(recent)))
    for _, payload in rows:
        code = failure_code(payload)
        if code:
            payload.update(ling_error=code, content=ERROR_TEXT.get(code, payload["content"]))
    return [{"name": doc.name, "turn_id": doc.turn_id, "sequence": doc.sequence,
             "message": payload, "redacted": payload is None} for doc, payload in rows]


@frappe.whitelist(methods=["POST"])
def rename_session(session, title):
    doc = own_session(session, lock=True)
    with managed_write():
        doc.title = _text(title, 140)
        doc.save()
    return {"name": doc.name, "title": doc.title}


@frappe.whitelist(methods=["POST"])
def delete_session(session):
    doc = own_session(session, lock=True)
    if state(doc).get("status") == "running":
        frappe.throw("Wait for the active turn before deleting the conversation.")
    with managed_write():
        for name in frappe.get_all("Ling AI Chat Message", filters={"session": session}, pluck="name"):
            frappe.delete_doc("Ling AI Chat Message", name)
        frappe.delete_doc(doc.doctype, doc.name)
    return {"deleted": True}


@frappe.whitelist(methods=["POST"])
def send_message(session, message, request_id):
    actor()
    require_enabled()
    message = _text(message, 8000)
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", request_id):
        frappe.throw("Provide a request_id of 8–64 letters, digits, dashes or underscores.")
    doc = own_session(session, lock=True)
    turn = hashlib.sha256(f"{session}:{request_id}".encode()).hexdigest()
    previous = frappe.db.get_value("Ling AI Chat Message", {"session": session, "turn_id": turn, "sequence": 0}, "payload")
    if previous:
        if frappe.parse_json(previous).get("content") != message:
            frappe.throw("This request_id was used with a different message.")
        return {"session": session, "turn_id": turn, "duplicate": True}
    if state(doc).get("status") == "running":
        frappe.throw("This conversation already has an active turn.")
    limits = settings()
    bucket = f"ling-ai-rate:{frappe.local.site}:{actor()}:{int(time.time()) // 60}"
    count = frappe.cache.incr(bucket)
    frappe.cache.expire(bucket, 120)
    if count > limits["requests_per_minute"]:
        frappe.throw("AI request rate limit reached.")
    append(session, turn, 0, {"role": "user", "content": message})
    save_state(doc, {"turn_id": turn, "status": "running", "deadline": time.time() + limits["turn_timeout"],
                    "rounds": 0, "calls": 0, "sequence": 1, "sources": [], "usage": {"input_tokens": 0, "output_tokens": 0}})
    frappe.enqueue("ling_ielts.ai.agent.run_turn", session=session, turn=turn, queue="short",
                   timeout=limits["turn_timeout"] + 30, enqueue_after_commit=True)
    return {"session": session, "turn_id": turn, "status": "running"}


@frappe.whitelist(methods=["POST"])
def check_provider():
    """Admin-only synthetic capability check. Sends no ERP facts."""
    from ling_ielts.ai import deepseek
    from ling_ielts.ai.contracts import AgentError
    actor()
    if "System Manager" not in frappe.get_roles() or not frappe.has_permission("System Settings", "read"):
        frappe.throw("System Manager access is required.", frappe.PermissionError)
    limits = settings()
    schema = [{"type": "function", "function": {"name": "echo_test", "description": "Synthetic capability check.",
        "parameters": {"type": "object", "properties": {"value": {"type": "string", "enum": ["ping"]}},
                       "required": ["value"], "additionalProperties": False}}}]
    messages = [{"role": "user", "content": "Call echo_test exactly once with value ping. This is a synthetic API test."}]
    try:
        first, usage = deepseek.complete(messages, schema, limits, 256)
        calls = first.get("tool_calls", [])
        if len(calls) != 1 or calls[0]["function"]["name"] != "echo_test" or frappe.parse_json(calls[0]["function"]["arguments"]) != {"value": "ping"}:
            return {"success": False, "error": "MODEL_TOOL_CALLING_UNVERIFIED"}
        messages.extend([first, {"role": "tool", "tool_call_id": calls[0]["id"], "content": "pong"}])
        second, final_usage = deepseek.complete(messages, schema, limits, 256)
        return {"success": bool(second.get("content") and not second.get("tool_calls")),
                "model": frappe.conf.get("ling_ai_model", "deepseek-flash"),
                "usage": {key: usage[key] + final_usage[key] for key in usage}}
    except AgentError as exc:
        return {"success": False, "error": exc.code}
