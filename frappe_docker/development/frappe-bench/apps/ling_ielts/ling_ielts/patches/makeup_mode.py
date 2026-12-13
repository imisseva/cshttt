import frappe


def execute():
    # Preserve previously approved schedules without firing calendar or notification hooks.
    dt = "Instructor Reschedule Request"
    frappe.db.set_value(dt, {"resolution_type": "Dạy bù online"},
                        {"resolution_type": "Dạy bù", "makeup_mode": "Online", "new_room": None},
                        update_modified=False)
    frappe.db.set_value(dt, {"resolution_type": "Dạy bù", "makeup_mode": ["is", "not set"]},
                        "makeup_mode", "Trực tiếp", update_modified=False)
