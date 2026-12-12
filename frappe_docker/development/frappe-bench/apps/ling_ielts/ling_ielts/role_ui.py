"""Persona labels and a per-login Ling sidebar; does not grant any permissions."""
import frappe
from ling_ielts.role_access import navigation_allowed, persona


def context():
    kind = persona()
    labels = {"manager": "Quản lý", "teacher": "Giáo viên", "student": "Học viên", "guardian": "Phụ huynh", "staff": "Nhân viên"}
    from ling_ielts.setup_roles import LING_ROLE_PROFILES
    return {"persona": kind, "label": labels.get(kind, "Tài khoản"), "can_manage": kind == "manager",
            "assignable_profiles": list(LING_ROLE_PROFILES) if kind == "manager" else []}


def boot_session(bootinfo):
    bootinfo.ling_access = context()
    for entry in (bootinfo.get("module_sidebars") or {}).values():
        if entry.get("app") != "ling_ielts":
            continue
        if not any(row.get("link_to") == "ling-ai-chat" for row in entry.get("items", [])):
            entry.setdefault("items", []).insert(1, {"name": "ling-ai-chat-shortcut", "type": "Link",
                "label": "Trợ lý AI", "link_type": "Page", "link_to": "ling-ai-chat", "icon": "message-circle", "indent": 0})
        items = []
        section = None
        children = []

        def flush():
            if children:
                if section:
                    items.append(section)
                items.extend(children)

        for item in entry.get("items", []):
            if item.get("type") == "Section Break":
                flush()
                section = item
                children = []
                continue
            allowed = item.get("link_type") != "DocType" or navigation_allowed(item.get("link_to"))
            if item.get("link_type") == "Page" and item.get("link_to") == "permission-manager":
                allowed = persona() == "manager" and "System Manager" in frappe.get_roles()
            if allowed:
                if section:
                    children.append(item)
                else:
                    items.append(item)
        flush()
        entry["items"] = items
