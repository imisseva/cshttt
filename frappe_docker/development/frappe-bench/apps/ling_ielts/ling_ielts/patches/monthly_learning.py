import frappe


def execute():
    if not frappe.db.exists("Notification Type", "Ling Monthly Learning"):
        frappe.get_doc({"doctype": "Notification Type", "type_name": "Ling Monthly Learning", "enabled": 1}).insert()
    settings = frappe.get_single("Ling AI Settings")
    settings.monthly_reports_enabled = 1
    settings.monthly_reports_email = 0
    settings.save()
