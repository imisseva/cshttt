"""In-app notices for class changes, linked to the recipient's document."""
import frappe
from frappe.utils import escape_html, formatdate, get_time

from ling_ielts.ling_online import _get_instructor_email


def _send(user, ref, subject):
    if not user or user in ("Guest", "Administrator") or not frappe.db.get_value("User", user, "enabled"):
        return
    frappe.get_doc(dict(doctype="Notification Log", type="Alert", for_user=user,
                        from_user=frappe.session.user, document_type=ref.doctype,
                        document_name=ref.name, subject=escape_html(subject))).insert(ignore_permissions=True)


def transfer(doc, *, completed=False):
    user, email = frappe.db.get_value("Student", doc.student, ["user", "student_email_id"]) or (None, None)
    if not (user or email):
        return
    old = doc.current_student_group or doc.current_program
    new = doc.new_student_group or doc.new_program
    if completed:
        text = f"Bạn đã chuyển từ lớp {old} sang lớp {new}. Hãy xem lịch học mới."
    else:
        text = f"Đề xuất chuyển từ {old} sang {new}. Vào Học phí & Chuyển cấp để phản hồi."
    _send(user or email, doc, text)


def teaching_rejected(doc):
    user = _get_instructor_email(doc.instructor)
    if not user or not frappe.db.get_value("User", user, "enabled"):
        frappe.throw(frappe._("Không thể gửi lý do từ chối. Hãy kiểm tra tài khoản liên kết của giáo viên."))
    when = f"{formatdate(doc.schedule_date)} lúc {get_time(doc.from_time):%H:%M}"
    frappe.get_doc(dict(
        doctype="Notification Log", type="Alert", for_user=user, from_user=frappe.session.user,
        document_type=doc.doctype, document_name=doc.name,
        subject=escape_html(f"Đơn xin nghỉ dạy lớp {doc.student_group} ngày {when} bị từ chối"),
        email_content=escape_html(f"Lý do từ chối: {doc.rejection_reason}"),
    )).insert(ignore_permissions=True)


def teaching(doc, schedule=None):
    if doc.resolution_type not in ("Dạy bù", "Đổi giáo viên"):
        return
    owner = _get_instructor_email(doc.instructor)
    if schedule is None:
        if doc.status == "Chờ duyệt":
            _send(owner, doc, f"Đã đăng ký {doc.resolution_type.lower()} cho lớp {doc.student_group}. Đang chờ duyệt.")
        return
    when = f"{schedule.student_group}, {formatdate(schedule.schedule_date)}, {get_time(schedule.from_time):%H:%M}–{get_time(schedule.to_time):%H:%M}"
    if doc.resolution_type == "Dạy bù":
        _send(owner, schedule, f"Đã duyệt lịch dạy bù lớp {when} ({doc.makeup_mode}).")
    else:
        _send(owner, doc, f"Đã duyệt đổi giáo viên lớp {when}. Giáo viên mới là {doc.replacement_instructor}.")
        _send(_get_instructor_email(doc.replacement_instructor), schedule, f"Bạn được phân công dạy thay lớp {when}.")
