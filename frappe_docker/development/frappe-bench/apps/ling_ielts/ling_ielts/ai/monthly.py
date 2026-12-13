"""Monthly, recipient-scoped reports and suggested study actions. No automatic Plan writes."""
import hashlib

import frappe
from frappe.utils import getdate, get_first_day, get_last_day, add_days, now_datetime, get_url
from frappe.model import get_permitted_fields

from ling_ielts.ai.reports import report_facts, owned_report
from ling_ielts.ai.security import check_student, fresh_permissions, scope_valid
from ling_ielts.ai.storage import managed_write

TYPE = "Ling Monthly Learning"


def period(today=None):
    end = add_days(get_first_day(getdate(today)), -1)
    return get_first_day(end), end


def recipients(student):
    doc = frappe.get_doc("Student", student)
    if not doc.enabled:
        return []
    users = set()
    # The existing student permission model binds identity through Student.user.
    user = doc.user
    if user and frappe.db.exists("User", {"name": user, "enabled": 1}) and "Student" in frappe.get_roles(user):
        users.add(user)
    from ling_ielts.relationships import is_guardian_user
    for row in doc.guardians or []:
        guardian = frappe.get_doc("Guardian", row.guardian)
        user = guardian.user or guardian.email_address
        if user and frappe.db.exists("User", {"name": user, "enabled": 1}) and "Guardian" in frappe.get_roles(user) and is_guardian_user(student, user):
            users.add(user)
    return sorted(users)


def report_text(facts, start, end):
    metrics = facts["data"]["metrics"]
    lines = [f"KẾT QUẢ HỌC TẬP {getdate(start):%m/%Y}", f"Kỳ dữ liệu: {start} đến {end}"]
    counts = metrics.get("attendance_counts")
    if metrics.get("submitted_attendance_records") and counts is not None:
        lines.append(f"Điểm danh đã ghi nhận: có mặt {counts['Present']}, vắng {counts['Absent']}, nghỉ phép {counts['Leave']}.")
    else:
        lines.append("Chưa có đủ dữ liệu điểm danh đã Submit trong kỳ; không suy ra tỷ lệ chuyên cần.")
    score = metrics.get("average_score_on_scale_9")
    lines.append(f"Điểm trung bình các kết quả được phép xem trên thang 9: {score}. Đây không phải IELTS overall band." if score is not None
        else "Chưa có đủ kết quả đánh giá tương thích trên thang 9 trong kỳ.")
    if facts["metadata"]["truncated"]:
        lines.append("Dữ liệu vượt giới hạn truy xuất; không kết luận toàn bộ tháng.")
    if facts["metadata"]["missing_data"]:
        lines.append("Một số nguồn dữ liệu thiếu hoặc không được phép xem; chỉ sử dụng dữ liệu hiện có.")
    next_start = add_days(end, 1)
    lines += ["", f"GỢI Ý KẾ HOẠCH CẢI THIỆN {getdate(next_start):%m/%Y}",
        "Đây là gợi ý dựa trên dữ liệu được phép xem, không phải nhận xét mới của giáo viên hay Learning Plan đã xác nhận."]
    courses = {}
    for row in facts["data"]["sections"]["assessments"]["data"].get("records", []):
        if row.get("course") and row.get("maximum_score") == 9 and row.get("total_score") is not None and 0 <= row["total_score"] <= 9:
            courses.setdefault(row["course"], []).append(row["total_score"])
    focus = None
    if courses and not facts["metadata"]["truncated"]:
        course = min(courses, key=lambda c: sum(courses[c]) / len(courses[c]))
        course_doc = frappe.get_doc("Course", course)
        if frappe.has_permission("Course", "read", doc=course_doc) and "course_name" in get_permitted_fields("Course"):
            focus = course_doc.course_name
            facts["metadata"]["sources"].append({"doctype": "Course", "name": course, "fields": ["course_name"]})
    lines += ["Tuần đầu: xem lại bài đã được chấm và ghi lại các lỗi thường gặp.",
        f"Các tuần tiếp theo: ưu tiên luyện {focus}, môn có điểm trung bình thấp nhất trong các kết quả tương thích kỳ này." if focus
        else "Các tuần tiếp theo: trao đổi với giáo viên để xác định kỹ năng cần ưu tiên; chưa đủ dữ liệu để kết luận kỹ năng yếu.",
        "Sau mỗi buổi luyện: ghi lại lỗi, sửa bài và ôn lại phần còn chưa chắc.",
        "Cuối tháng: đối chiếu kết quả mới với các bài cùng môn, loại đánh giá và thang điểm."]
    if metrics.get("present_rate") is not None and metrics["present_rate"] < 80:
        lines.append("Sắp xếp lịch học ổn định và trao đổi với giáo viên về các buổi cần học bù; tỷ lệ chỉ phản ánh các bản ghi đã có.")
    lines.append("Học viên có thể xem lại gợi ý và tự tạo kế hoạch cá nhân tại /learning-plans.")
    return "\n".join(lines)


def check_schedule():
    settings = frappe.get_single("Ling AI Settings")
    if not settings.monthly_reports_enabled:
        return
    now = now_datetime()
    day = min(int(settings.monthly_day or 1), get_last_day(now).day)
    target = now.replace(day=day, hour=int(settings.monthly_hour or 8),
                         minute=int(settings.monthly_minute or 0), second=0, microsecond=0)
    batch = now.strftime("%Y-%m")
    if now.date() != target.date() or now < target or settings.monthly_last_batch == batch:
        return
    schedule_due()
    frappe.db.set_single_value("Ling AI Settings", "monthly_last_batch", batch)


def schedule_due():
    if not frappe.get_single("Ling AI Settings").monthly_reports_enabled:
        return
    start, end = period()
    for student in frappe.get_all("Student", filters={"enabled": 1}, pluck="name"):
        for user in recipients(student):
            frappe.enqueue("ling_ielts.ai.monthly.deliver", student=student, user=user,
                start=str(start), end=str(end), queue="short", timeout=120, enqueue_after_commit=True)


def deliver(student, user, start, end):
    if not frappe.get_single("Ling AI Settings").monthly_reports_enabled:
        return {"skipped": True}
    first, last = getdate(start), getdate(end)
    if first != get_first_day(first) or last != get_last_day(first) or last >= get_first_day(getdate()):
        frappe.throw("Chỉ gửi kỳ tháng đầy đủ đã kết thúc.")
    original = frappe.session.user
    try:
        # A current locking read serializes duplicate jobs for this student.
        frappe.get_doc("Student", student, for_update=True)
        if user not in recipients(student):
            return {"skipped": True}
        frappe.set_user(user); fresh_permissions(); check_student(student)
        key = hashlib.sha256(f"{student}|{user}|{first}|{last}".encode()).hexdigest()
        existing = frappe.db.get_value("Ling AI Progress Report", {"monthly_key": key}, "name")
        if existing:
            doc = owned_report(existing)
            if doc.monthly_notification:
                return {"report": doc.name, "duplicate": True}
        else:
            with managed_write():
                doc = frappe.get_doc({"doctype": "Ling AI Progress Report", "student": student,
                    "requested_by": user, "period_start": first, "period_end": last,
                    "monthly_key": key, "status": "Queued"}).insert()
        facts = report_facts(student, first, last)
        content = report_text(facts, first, last)
        if not scope_valid(facts["metadata"]["sources"]):
            frappe.throw("Quyền nguồn dữ liệu đã thay đổi.", frappe.PermissionError)
        # A narrowly scoped, managed native save persists server-generated
        # permlevel-1 content. Owner/student/source authorization was checked
        # above; controller and Link validation still run (unlike db_set).
        with managed_write():
            doc.update({"content": content, "facts": frappe.as_json(facts),
                "sources": frappe.as_json(facts["metadata"]["sources"]),
                "missing_data": frappe.as_json(facts["metadata"]["missing_data"]),
                "status": "Ready", "generated_at": now_datetime()})
            doc.save(ignore_permissions=True)
        # Narrow native delivery operation after recipient-specific authorization.
        frappe.set_user("Administrator")
        link = "/monthly-progress?report=" + doc.name
        notice = frappe.get_doc({"doctype": "Notification Log", "for_user": user, "from_user": "Administrator",
            "type": TYPE, "document_type": doc.doctype, "document_name": doc.name, "link": link,
            "subject": f"Ling IELTS — Kết quả và gợi ý học tập {first:%m/%Y}",
            "email_content": "Báo cáo tháng và gợi ý cải thiện đã sẵn sàng. Mở Báo cáo hằng tháng trong Portal để xem theo quyền tài khoản."}).insert()
        frappe.set_user(user)
        with managed_write():
            doc.monthly_notification = notice.name
            config = frappe.get_single("Ling AI Settings")
            if config.monthly_reports_email and frappe.db.exists("Email Account", {"enable_outgoing": 1}):
                from frappe.utils import escape_html
                # Email is a notice/link only; data access is checked again on open.
                frappe.sendmail(recipients=[frappe.db.get_value("User", user, "email")],
                    subject=f"Ling IELTS — Báo cáo học tập {first:%m/%Y}",
                    message='<p>Báo cáo và gợi ý học tập đã sẵn sàng.</p><p><a href="'+escape_html(get_url(link))+'">Đăng nhập để xem báo cáo</a></p>',
                    delayed=True, reference_doctype=doc.doctype, reference_name=doc.name)
                doc.monthly_email_queued = 1
            doc.save()
        return {"report": doc.name, "notified": True}
    finally:
        frappe.set_user(original)


@frappe.whitelist()
def list_monthly():
    fresh_permissions()
    rows = frappe.get_list("Ling AI Progress Report", filters={"requested_by": frappe.session.user,
        "monthly_key": ["is", "set"], "status": "Ready"},
        fields=["name", "student", "period_start", "period_end"], order_by="period_start desc", limit=100)
    result = []
    for row in rows:
        try:
            owned_report(row.name)
        except (frappe.PermissionError, frappe.DoesNotExistError):
            continue
        row.student_name = frappe.db.get_value("Student", row.student, "student_name")
        result.append(row)
    return {"reports": result}
