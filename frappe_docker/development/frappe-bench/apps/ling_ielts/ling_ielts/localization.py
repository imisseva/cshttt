"""Native Vietnamese UI defaults; identifiers and business values stay unchanged."""
import json
from pathlib import Path

import frappe


def enable_vietnamese_once():
    """Migrate Ling accounts once, then respect each user's language preference."""
    marker = "ling_vietnamese_ui_v1"
    if frappe.db.get_default(marker):
        return
    if not frappe.db.exists("Language", "vi"):
        frappe.throw("Vietnamese (vi) must be installed before enabling the Ling interface.")

    ling_roles = {"Education Manager", "Instructor", "Student", "Guardian"}
    users = []
    for user in frappe.get_all("User", filters={"enabled": 1}, fields=["name", "language"]):
        if user.language not in (None, "", "en"):
            continue
        if user.name == "Administrator" or ling_roles.intersection(frappe.get_roles(user.name)):
            users.append(dict(user))

    # Keep the previous non-secret preferences private to this site, outside app/Git.
    backup = Path(frappe.get_site_path("private", "code_backups", "language_before_vi_v1.json"))
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        backup.write_text(json.dumps({"system_language": frappe.get_system_settings("language"),
                                      "users": users}, ensure_ascii=False, indent=2), encoding="utf-8")

    settings = frappe.get_single("System Settings")
    settings.language = "vi"
    settings.save(ignore_permissions=True)
    for user in users:
        frappe.db.set_value("User", user["name"], "language", "vi", update_modified=False)
        frappe.clear_cache(user=user["name"])
    frappe.db.set_default(marker, "1")
    from frappe.translate import clear_cache
    clear_cache()
