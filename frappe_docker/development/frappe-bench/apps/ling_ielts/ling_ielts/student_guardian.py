"""Guardian requirement based on completed years of age (>18 means 19+)."""
import frappe
from frappe import _
from frappe.utils import getdate, today


def completed_age(birth_date, on_date):
    birth, current = getdate(birth_date), getdate(on_date)
    if birth > current:
        raise ValueError("Birth date is in the future")
    return current.year - birth.year - ((current.month, current.day) < (birth.month, birth.day))


def validate_guardian_by_age(doc, method=None):
    if not doc.date_of_birth:
        frappe.throw(_("Hãy nhập Ngày sinh để xác định yêu cầu người giám hộ."))
    try:
        age = completed_age(doc.date_of_birth, today())
    except ValueError:
        frappe.throw(_("Ngày sinh không được nằm trong tương lai."))
    if age <= 18 and not any(row.guardian for row in (doc.guardians or [])):
        frappe.throw(_("Học viên 18 tuổi trở xuống phải có ít nhất một người giám hộ. Từ đủ 19 tuổi mới được để trống Guardians."))
