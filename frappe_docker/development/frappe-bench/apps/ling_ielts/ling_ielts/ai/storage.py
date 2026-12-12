"""Server-managed chat records. Business facts in history require fresh authorization."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json

import frappe
from frappe.model.document import Document

from ling_ielts.ai.security import actor, own_session, scope_valid

_managed = ContextVar("ling_ai_managed_write", default=False)


@contextmanager
def managed_write():
    token = _managed.set(True)
    try:
        yield
    finally:
        _managed.reset(token)


class ManagedDocument(Document):
    def validate(self):
        actor()
        if not _managed.get():
            frappe.throw("Use the AI API to modify this document.", frappe.PermissionError)
        if self.doctype == "Ling AI Chat Session":
            if self.user != actor():
                frappe.throw("Conversation access denied.", frappe.PermissionError)
        elif self.doctype == "Ling AI Chat Message":
            own_session(self.session)
        elif self.requested_by != actor():
            frappe.throw("Report access denied.", frappe.PermissionError)

    def on_trash(self):
        self.validate()


def state(doc):
    return frappe.parse_json(doc.run_state or "{}")


def save_state(doc, value):
    doc.db_set("run_state", frappe.as_json(value))


def append(session, turn, seq, payload, sources=None, kind=None):
    own_session(session)
    # The doctype uses ``autoname: hash``, so ``set_name`` is ignored and every insert
    # gets a random name. Dedupe on the logical key so a resumed turn cannot store the
    # same message twice.
    existing = frappe.db.get_value(
        "Ling AI Chat Message",
        {"session": session, "turn_id": turn, "sequence": seq},
        "name",
    )
    if existing:
        return existing
    with managed_write():
        doc = frappe.get_doc({"doctype": "Ling AI Chat Message",
            "session": session, "turn_id": turn, "sequence": seq,
            "kind": kind or payload["role"], "payload": frappe.as_json(payload),
            "sources": frappe.as_json(sources or [])})
        # Payload/sources deliberately have permlevel 1 to block raw REST access.
        # Only this managed, owner-checked API may write those protected fields;
        # otherwise native field filtering silently drops non-admin messages.
        doc.insert(ignore_permissions=True)
    return doc.name


def history(session, start=0, limit=100, recent=False):
    own_session(session)
    names = frappe.get_all("Ling AI Chat Message", filters={"session": session},
                           fields=["name", "turn_id", "sequence"], start=start, limit=limit,
                           order_by="creation desc, sequence desc" if recent else "creation asc, sequence asc")
    if recent:
        names.reverse()
    docs = [frappe.get_doc("Ling AI Chat Message", r.name) for r in names]
    blocked = set()
    for turn in {doc.turn_id for doc in docs}:
        # Sources may be outside the requested page. Redact the entire turn consistently.
        for row in frappe.get_all("Ling AI Chat Message", filters={"session": session, "turn_id": turn}, fields=["sources"], limit=0):
            if not scope_valid(frappe.parse_json(row.sources or "[]")):
                blocked.add(turn)
                break
    return [(doc, None if doc.turn_id in blocked else frappe.parse_json(doc.payload)) for doc in docs]


def byte_budget(messages, tools):
    # Conservative UTF-8 byte bound, with headroom for protocol wrappers.
    return len(json.dumps({"messages": messages, "tools": tools}, ensure_ascii=False).encode()) + 2048


def build_context(session, system, tools, limits, current_turn):
    records = history(session, limit=limits["history_messages"] + 100, recent=True)
    groups = []
    for doc, payload in records:
        if not groups or groups[-1][0] != doc.turn_id:
            groups.append((doc.turn_id, []))
        if payload is not None:
            groups[-1][1].append(payload)
    base = [{"role": "system", "content": system}]
    selected = []
    for turn, items in reversed(groups):
        if not items:
            continue
        if items[0].get("role") != "user":
            continue  # The first retrieved old turn can start outside the selected tail.
        candidate = items + selected
        if len(candidate) > limits["history_messages"] or byte_budget(base + candidate, tools) > limits["context_budget"]:
            if turn == current_turn:
                from ling_ielts.ai.contracts import AgentError
                raise AgentError("CONTEXT_LIMIT", "Current turn exceeds context limits. Request a narrower range.")
            break
        selected = candidate
    return base + selected
