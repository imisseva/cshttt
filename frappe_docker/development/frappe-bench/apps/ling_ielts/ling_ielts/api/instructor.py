"""Create linked Desk accounts for Instructor records."""
import frappe
from frappe import _
from frappe.utils import validate_email_address

from ling_ielts.role_access import persona

DEFAULT_TEACHER_PASSWORD = "Teacher2026"
TEACHER_ROLE_PROFILE = "Ling IELTS - Giáo viên"


@frappe.whitelist()
def create_account(instructor, email=None):
	"""Create a Desk User with the teacher role profile and default password for an Instructor."""
	if persona() != "manager":
		frappe.throw(_("Chỉ quản lý mới được tạo tài khoản giáo viên."), frappe.PermissionError)
	frappe.has_permission("User", "create", throw=True)

	doc = frappe.get_doc("Instructor", instructor)
	doc.check_permission("write")

	target_email = (email if email is not None else doc.get("custom_email") or "").strip().lower()
	if not target_email:
		frappe.throw(_("Vui lòng nhập Email tài khoản giáo viên trước khi tạo tài khoản."))
	validate_email_address(target_email, throw=True)

	duplicate = frappe.db.get_value(
		"Instructor",
		{"custom_email": target_email, "name": ["!=", doc.name]},
		"name",
	)
	if duplicate:
		frappe.throw(_("Email {0} đã được liên kết với giáo viên {1}.").format(target_email, duplicate))

	if frappe.db.exists("User", target_email) or frappe.db.exists("User", {"email": target_email}):
		frappe.throw(_("Tài khoản {0} đã tồn tại.").format(target_email))

	if not frappe.db.exists("Role Profile", TEACHER_ROLE_PROFILE):
		frappe.throw(_("Không tìm thấy Role Profile '{0}'.").format(TEACHER_ROLE_PROFILE))

	first_name = (doc.get("instructor_name") or target_email.split("@")[0]).strip()
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": target_email,
			"first_name": first_name,
			"gender": doc.get("gender"),
			"enabled": 1,
			"user_type": "System User",
			"language": frappe.get_system_settings("language") or "vi",
			"send_welcome_email": 0,
			"new_password": DEFAULT_TEACHER_PASSWORD,
			"role_profiles": [{"role_profile": TEACHER_ROLE_PROFILE}],
		}
	)
	user.flags.ignore_password_policy = True
	user.insert()

	if (doc.get("custom_email") or "").strip().lower() != target_email:
		doc.custom_email = target_email
		doc.save()

	return {
		"user": user.name,
		"role_profile": TEACHER_ROLE_PROFILE,
		"default_password": DEFAULT_TEACHER_PASSWORD,
	}
