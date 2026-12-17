"""Persona labels and a per-login Ling sidebar; does not grant any permissions."""
import frappe
from ling_ielts.role_access import navigation_allowed, persona


def route_login():
    """Frappe v16 establishes the password session before before_request."""
    request = frappe.local.request
    if request.method == "OPTIONS" or frappe.session.user == "Guest":
        return

    path = request.path.rstrip("/") or "/"
    root = path.split("/", 2)[1]
    cmd = frappe.form_dict.get("cmd")
    login = cmd == "login" or path == "/api/method/login"
    if login:
        response = frappe.local.response
        if response.get("message") not in ("Logged In", "No App"):
            return
    elif cmd or request.method not in ("GET", "HEAD") or root not in (
        "", "login", "desk", "app", "apps", "ling-portal", "edu-portal"
    ):
        return

    portal = persona() in ("student", "guardian")
    # Never direct a website-only account without Desk permissions into Desk.
    if not portal and "Desk User" not in frappe.get_roles():
        return
    target = "/ling-portal" if portal else "/desk/ling-ielts/ling-overview"
    if login:
        response.update(home_page=target, redirect_to=target)
        return

    # The login page can prefer a stale redirect-to or last_visited over home_page.
    if path in ("/", "/login") or (portal and root in ("desk", "app", "apps", "edu-portal")) or (
        not portal and root in ("ling-portal", "edu-portal")
    ):
        from werkzeug.exceptions import HTTPException
        from werkzeug.utils import redirect

        result = redirect(target, code=302)
        result.headers["Cache-Control"] = "private, no-store"
        raise HTTPException(response=result)


def context():
    kind = persona()
    labels = {"manager": "Quản lý", "teacher": "Giáo viên", "student": "Học viên", "guardian": "Phụ huynh", "staff": "Nhân viên"}
    from ling_ielts.setup_roles import LING_ROLE_PROFILES
    default_scale = (
        frappe.db.get_value("Grading Scale", {"name": "Ling IELTS Default", "docstatus": 1}, "name")
        or frappe.db.get_value("Grading Scale", {"docstatus": 1}, "name")
    )
    return {"persona": kind, "label": labels.get(kind, "Tài khoản"), "can_manage": kind == "manager",
            "assignable_profiles": list(LING_ROLE_PROFILES) if kind == "manager" else [],
            "default_grading_scale": default_scale}


def _learning_links(items):
    """Extend only the current user's menu, without granting document access."""
    existing = {item.get("link_to") or item.get("url") for item in items}
    for key, title, icon, links in (
        ("study", "Học tập & Tài liệu", "book-open", (
            ("Thư viện học tập", "Learning Resource", "/learning-resources"),
            ("Quản lý tài liệu", "Learning Resource", None),
            ("Tài liệu học tập", "Learning Material", None),
            ("Tài liệu kiểm tra", "Assessment Resource", None),
            ("File đính kèm", "Learning Resource File", None),
        )),
        ("settings", "Cài đặt & Tự động hóa", "settings", (
            ("Cài đặt AI và gửi hằng tháng", "Ling AI Settings", None),
            ("Cài đặt kho tài liệu", "Learning Resource Settings", None),
            ("Lịch chạy tự động", "Scheduled Job Type", None),
        )),
    ):
        children = []
        for label, doctype, url in links:
            if (url or doctype) in existing or not frappe.has_permission(doctype, "read"):
                continue
            if not url and key == "study" and not frappe.has_permission(doctype, "create"):
                continue
            target = {"link_type": "URL", "url": url, "open_in_new_tab": 1} if url else {
                "link_type": "DocType", "link_to": doctype}
            children.append({"name": f"ling-{key}-{frappe.scrub(url or doctype)}".replace("/", ""),
                             "type": "Link", "label": label, "child": 1, "indent": 0, **target})
        if children:
            items.append({"name": f"ling-{key}", "label": title, "type": "Section Break",
                          "icon": icon, "indent": 1, "collapsible": 1, "keep_closed": 0})
            items.extend(children)


def boot_session(bootinfo):
    bootinfo.ling_access = context()
    for shell, entry in (bootinfo.get("module_sidebars") or {}).items():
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
        if bootinfo.ling_access["persona"] in ("manager", "teacher", "staff"):
            _learning_links(items)
        entry["items"] = items
        # Unscoped form links (including after save) use the canonical sidebar.
        # Explicit Education URLs still resolve through Frappe's normal router.
        if bootinfo.ling_access["persona"] in ("manager", "teacher"):
            routes = (bootinfo.get("canonical_shell") or {}).get("DocType", {})
            for item in items:
                target = item.get("link_to")
                if item.get("link_type") == "DocType" and routes.get(target) == "Education":
                    routes[target] = shell
