import frappe


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/ling-assistant"
        raise frappe.Redirect
    context.no_cache = 1
    context.title = "Trợ lý AI · Ling IELTS"
    context.csrf_token = frappe.sessions.get_csrf_token()


no_cache = 1
