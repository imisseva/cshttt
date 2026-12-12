"""One verified guardian relationship for Desk, Portal and AI authorization."""
import frappe


def guardian_sql(user):
    value = frappe.db.escape(user)
    return ("SELECT name FROM `tabGuardian` WHERE `user`=" + value +
            " OR (COALESCE(`user`,'')='' AND LOWER(email_address)=LOWER(" + value + "))")


def ward_students(user):
    return frappe.db.sql("SELECT DISTINCT parent FROM `tabStudent Guardian` WHERE parenttype='Student' "
                         f"AND guardian IN ({guardian_sql(user)})", pluck=True)


def is_guardian_user(student, user):
    return bool(student and user and user != "Guest" and student in ward_students(user))
