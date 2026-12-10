from __future__ import annotations

import frappe


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/ling-portal"
        raise frappe.Redirect

    context.no_cache = 1
    context.title = "Ling IELTS Portal"
    context.user_fullname = frappe.db.get_value("User", frappe.session.user, "full_name") or frappe.session.user
    context.csrf_token = frappe.sessions.get_csrf_token()
