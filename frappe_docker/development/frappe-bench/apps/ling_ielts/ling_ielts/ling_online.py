"""Tích hợp tự động tạo link Google Meet (Google Calendar API), gửi email và thông báo in-app cho buổi học Online."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import cint, escape_html, format_date, get_datetime, getdate, today

from ling_ielts.student_guardian import completed_age

ACTIVE_ONLINE_STATUSES = ("", "Đã xếp", "Dạy bù", "Đã dời lịch")
CANCELLED_ONLINE_STATUSES = ("Nghỉ - chờ bù",)


def _to_hhmm(value) -> str:
	if isinstance(value, timedelta):
		total_seconds = int(value.total_seconds())
		hours, rem = divmod(total_seconds, 3600)
		return f"{hours:02d}:{rem // 60:02d}"
	text = str(value or "").strip()
	parts = text.split(":")
	if len(parts) >= 2:
		return f"{int(parts[0]):02d}:{int(parts[1]):02d}"
	return text


def _combine_schedule_dt(schedule_date, time_val) -> datetime:
	return get_datetime(f"{schedule_date} {_to_hhmm(time_val)}:00")


def _is_active_online_session(doc) -> bool:
	status = (doc.get("custom_session_status") or "Đã xếp").strip()
	return bool(cint(doc.get("custom_is_online"))) and status in ACTIVE_ONLINE_STATUSES


def _should_cancel_online_session(doc) -> bool:
	status = (doc.get("custom_session_status") or "Đã xếp").strip()
	has_artifacts = bool(doc.get("custom_google_event_id") or doc.get("custom_online_notified_hash"))
	if not has_artifacts:
		return False
	return (not cint(doc.get("custom_is_online"))) or (status in CANCELLED_ONLINE_STATUSES)


def compute_notification_hash(doc) -> str:
	"""Băm thông tin buổi học + link Meet để tránh gửi trùng khi lưu lại không đổi nội dung."""
	payload = {
		"student_group": doc.get("student_group") or "",
		"course": doc.get("course") or "",
		"instructor": doc.get("instructor") or "",
		"schedule_date": str(doc.get("schedule_date") or ""),
		"from_time": _to_hhmm(doc.get("from_time")),
		"to_time": _to_hhmm(doc.get("to_time")),
		"custom_is_online": cint(doc.get("custom_is_online")),
		"custom_session_status": doc.get("custom_session_status") or "Đã xếp",
		"custom_online_meeting_link": (doc.get("custom_online_meeting_link") or "").strip(),
	}
	return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def get_active_google_calendar() -> str | None:
	"""Tìm Google Calendar đang bật đồng bộ chiều đẩy và đã có refresh_token."""
	calendars = frappe.get_all(
		"Google Calendar",
		filters={"enable": 1, "push_to_google_calendar": 1},
		fields=["name"],
		order_by="modified desc",
		limit_page_length=20,
	)
	for row in calendars:
		try:
			cal_doc = frappe.get_doc("Google Calendar", row.name)
			if cal_doc.get_password("refresh_token", raise_exception=False):
				return row.name
		except Exception:
			continue
	return None


def _get_google_calendar_client(google_calendar_name: str):
	from frappe.integrations.doctype.google_calendar.google_calendar import get_google_calendar_object

	return get_google_calendar_object(google_calendar_name)


def _format_google_dates(starts_on: datetime, ends_on: datetime) -> dict:
	from frappe.integrations.doctype.google_calendar.google_calendar import (
		format_date_according_to_google_calendar,
	)

	return format_date_according_to_google_calendar(0, starts_on, ends_on)


def _build_google_event_body(doc, include_conference: bool = True, request_id: str | None = None) -> dict:
	starts_on = _combine_schedule_dt(doc.schedule_date, doc.from_time)
	ends_on = _combine_schedule_dt(doc.schedule_date, doc.to_time)
	instructor_label = doc.get("instructor_name") or doc.get("instructor") or ""
	course_label = doc.get("course") or ""
	group_label = doc.get("student_group") or ""
	status_label = doc.get("custom_session_status") or "Đã xếp"

	body = {
		"summary": f"[Online] {course_label} - {group_label}".strip(" -"),
		"description": (
			f"Lớp: {group_label}\n"
			f"Môn học: {course_label}\n"
			f"Giáo viên: {instructor_label}\n"
			f"Hình thức: Học trực tuyến ({status_label})\n"
			f"Mã buổi học: {doc.name}"
		),
		"google_calendar_event": 1,
	}
	body.update(_format_google_dates(starts_on, ends_on))

	if include_conference:
		body["conferenceData"] = {
			"createRequest": {
				"requestId": request_id or doc.name,
				"conferenceSolutionKey": {"type": "hangoutsMeet"},
			}
		}
	return body


def _extract_meet_link(event_obj: dict, fallback: str = "") -> str:
	link = event_obj.get("hangoutLink") or ""
	if not link:
		for ep in (event_obj.get("conferenceData") or {}).get("entryPoints") or []:
			if ep.get("entryPointType") == "video" and ep.get("uri"):
				link = ep["uri"]
				break
	return link or fallback


def _sync_google_meet_event(doc, raise_on_error: bool = False) -> str:
	"""Tạo mới hoặc cập nhật sự kiện Google Calendar để lấy link Google Meet."""
	existing_link = (doc.get("custom_online_meeting_link") or "").strip()
	existing_event_id = (doc.get("custom_google_event_id") or "").strip()

	# Giữ nguyên link nếu người dùng tự dán tay và buổi học chưa gắn event Google nào.
	if existing_link and not existing_event_id:
		return existing_link

	calendar_name = (doc.get("custom_google_calendar") or "").strip() or get_active_google_calendar()
	if not calendar_name:
		msg = _(
			"Chưa có Google Calendar nào được bật 'Push to Google Calendar' và xác thực OAuth để tạo link Google Meet."
		)
		if raise_on_error:
			frappe.throw(msg)
		frappe.log_error(title="Ling IELTS Google Meet", message=msg)
		return existing_link

	service, account = _get_google_calendar_client(calendar_name)
	if not cint(getattr(account, "push_to_google_calendar", 1)):
		msg = _("Google Calendar '{0}' chưa bật Push to Google Calendar.").format(calendar_name)
		if raise_on_error:
			frappe.throw(msg)
		frappe.log_error(title="Ling IELTS Google Meet", message=msg)
		return existing_link

	calendar_id = account.google_calendar_id or "primary"

	if existing_event_id:
		try:
			current_event = service.events().get(calendarId=calendar_id, eventId=existing_event_id).execute()
			if current_event.get("status") != "cancelled":
				updated_body = dict(current_event)
				updated_body.update(
					_build_google_event_body(doc, include_conference=not bool(current_event.get("hangoutLink")))
				)
				updated_event = (
					service.events()
					.update(
						calendarId=calendar_id,
						eventId=existing_event_id,
						body=updated_body,
						conferenceDataVersion=1,
						sendUpdates="none",
					)
					.execute()
				)
				meet_link = _extract_meet_link(updated_event, fallback=existing_link)
				doc.db_set(
					{
						"custom_google_calendar": account.name,
						"custom_google_event_id": updated_event.get("id") or existing_event_id,
						"custom_online_meeting_link": meet_link,
					},
					update_modified=False,
				)
				return meet_link
		except Exception as exc:
			status_code = getattr(getattr(exc, "resp", None), "status", None)
			if status_code not in (404, 410):
				if raise_on_error:
					raise
				frappe.log_error(title="Ling IELTS Google Meet Update", message=frappe.get_traceback())
				return existing_link

	request_id = f"{doc.name}-{uuid.uuid4().hex[:8]}" if doc.get("custom_google_event_id") else doc.name
	body = _build_google_event_body(doc, include_conference=True, request_id=request_id)
	created_event = (
		service.events()
		.insert(calendarId=calendar_id, body=body, conferenceDataVersion=1, sendUpdates="none")
		.execute()
	)
	meet_link = _extract_meet_link(created_event)
	doc.db_set(
		{
			"custom_google_calendar": account.name,
			"custom_google_event_id": created_event.get("id") or "",
			"custom_online_meeting_link": meet_link,
		},
		update_modified=False,
	)
	return meet_link


def _field(row, key, default=None):
	return row.get(key, default) if isinstance(row, dict) else getattr(row, key, default)


def _get_instructor_email(instructor: str | None) -> str | None:
	if not instructor:
		return None
	row = frappe.db.get_value("Instructor", instructor, ["custom_email", "employee"], as_dict=True)
	if not row:
		return None
	email = (_field(row, "custom_email") or "").strip()
	emp_name = _field(row, "employee")
	if not email and emp_name:
		emp = frappe.db.get_value(
			"Employee", emp_name, ["user_id", "company_email", "personal_email"], as_dict=True
		)
		if emp:
			email = (_field(emp, "user_id") or _field(emp, "company_email") or _field(emp, "personal_email") or "").strip()
	return email.lower() if "@" in email else None


def _get_student_and_guardian_emails(student_group: str | None, underage_only_guardians: bool = True) -> tuple[list[str], list[str]]:
	if not student_group:
		return [], []
	sg = frappe.get_doc("Student Group", student_group)
	student_ids = [
		row.student
		for row in (sg.students or [])
		if getattr(row, "student", None) and cint(getattr(row, "active", 1))
	]
	if not student_ids:
		return [], []

	rows = frappe.get_all(
		"Student",
		filters={"name": ["in", student_ids]},
		fields=["name", "student_email_id", "user", "enabled", "date_of_birth"],
		limit_page_length=0,
	)
	student_emails: set[str] = set()
	target_ids: list[str] = []
	ref_today = getdate(today())

	for row in rows:
		if _field(row, "enabled") == 0:
			continue
		candidate = (_field(row, "student_email_id") or "").strip()
		user_val = _field(row, "user")
		if not candidate and user_val and "@" in str(user_val):
			candidate = str(user_val).strip()
		if "@" in candidate:
			student_emails.add(candidate.lower())

		if not underage_only_guardians:
			target_ids.append(_field(row, "name"))
		else:
			dob = _field(row, "date_of_birth")
			if dob:
				try:
					if completed_age(dob, ref_today) <= 18:
						target_ids.append(_field(row, "name"))
				except ValueError:
					pass

	guardian_emails: set[str] = set()
	if target_ids:
		links = frappe.get_all(
			"Student Guardian",
			filters={"parent": ["in", target_ids], "parenttype": "Student"},
			fields=["parent", "guardian"],
			limit_page_length=0,
		)
		guardian_ids = sorted({_field(l, "guardian") for l in links if _field(l, "guardian")})
		if guardian_ids:
			for g in frappe.get_all(
				"Guardian", filters={"name": ["in", guardian_ids]}, fields=["name", "email_address", "user"], limit_page_length=0
			):
				g_email = (_field(g, "email_address") or _field(g, "user") or "").strip().lower()
				if "@" in g_email:
					guardian_emails.add(g_email)

	guardian_emails -= student_emails
	return sorted(student_emails), sorted(guardian_emails)


def _create_in_app_notifications(emails: list[str], subject: str, description: str, doctype: str | None, docname: str | None):
	candidates = sorted({e.strip().lower() for e in (emails or []) if e and "@" in e})
	if not candidates:
		return
	try:
		users = frappe.get_all("User", filters={"name": ["in", candidates], "enabled": 1}, pluck="name")
		sender = getattr(getattr(frappe, "session", None), "user", None) or "Administrator"
		for user in users:
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"type": "Alert",
					"for_user": user,
					"from_user": sender,
					"subject": subject,
					"title": subject,
					"description": description,
					"email_content": description,
					"document_type": doctype,
					"document_name": docname,
				}
			).insert(ignore_permissions=True)
	except Exception:
		pass


def _render_online_email_html(doc, meet_link: str, is_teacher: bool, is_update: bool) -> tuple[str, str]:
	date_label = format_date(doc.get("schedule_date"))
	time_label = f"{_to_hhmm(doc.get('from_time'))} - {_to_hhmm(doc.get('to_time'))}"
	course_label = escape_html(doc.get("course") or "")
	group_label = escape_html(doc.get("student_group") or "")
	instructor_label = escape_html(doc.get("instructor_name") or doc.get("instructor") or "")
	status_label = escape_html(doc.get("custom_session_status") or "Đã xếp")
	safe_link = escape_html(meet_link)

	prefix = "[Cập nhật lịch học Online]" if is_update else "[Thông báo học Online]"
	role_prefix = "Lịch dạy Online" if is_teacher else "Lịch học Online"
	subject = f"{prefix} {doc.get('course') or ''} - {doc.get('student_group') or ''} ({date_label} {time_label})".strip()
	intro = (
		f"Bạn có lịch <strong>{role_prefix}</strong> cho lớp <strong>{group_label}</strong>."
		if not is_update
		else f"Thông tin buổi <strong>{role_prefix}</strong> của lớp <strong>{group_label}</strong> vừa được cập nhật."
	)
	html = f"""
	<div style="font-family: Arial, sans-serif; line-height: 1.6; color: #1f2937;">
		<p>Xin chào,</p>
		<p>{intro}</p>
		<table style="border-collapse: collapse; margin: 12px 0;">
			<tr><td style="padding: 4px 12px 4px 0;"><strong>Lớp:</strong></td><td>{group_label}</td></tr>
			<tr><td style="padding: 4px 12px 4px 0;"><strong>Môn học:</strong></td><td>{course_label}</td></tr>
			<tr><td style="padding: 4px 12px 4px 0;"><strong>Giáo viên:</strong></td><td>{instructor_label}</td></tr>
			<tr><td style="padding: 4px 12px 4px 0;"><strong>Ngày học:</strong></td><td>{escape_html(date_label)}</td></tr>
			<tr><td style="padding: 4px 12px 4px 0;"><strong>Khung giờ:</strong></td><td>{escape_html(time_label)}</td></tr>
			<tr><td style="padding: 4px 12px 4px 0;"><strong>Trạng thái:</strong></td><td>{status_label}</td></tr>
		</table>
		<p>
			<a href="{safe_link}" target="_blank" rel="noopener noreferrer"
			   style="display: inline-block; padding: 10px 18px; background: #1d4ed8; color: #ffffff;
					  text-decoration: none; border-radius: 6px; font-weight: bold;">
				Tham gia Google Meet
			</a>
		</p>
		<p style="font-size: 13px; color: #4b5563;">Hoặc mở trực tiếp: <a href="{safe_link}">{safe_link}</a></p>
	</div>
	"""
	return subject, html


def _send_online_notifications(doc, meet_link: str, is_update: bool, raise_on_error: bool = False) -> dict:
	teacher_email = _get_instructor_email(doc.get("instructor"))
	student_emails, guardian_emails = _get_student_and_guardian_emails(doc.get("student_group"), underage_only_guardians=True)
	if teacher_email:
		student_emails = [e for e in student_emails if e != teacher_email]
		guardian_emails = [e for e in guardian_emails if e != teacher_email]

	# Luôn tạo Notification Log trên web (kể cả khi chưa cấu hình SMTP gửi mail).
	date_label = format_date(doc.get("schedule_date"))
	time_label = f"{_to_hhmm(doc.get('from_time'))}–{_to_hhmm(doc.get('to_time'))}"
	notif_prefix = "Cập nhật lịch học Online" if is_update else "Link Google Meet đã sẵn sàng"
	notif_subject = f"{notif_prefix}: {doc.get('course') or doc.get('student_group') or ''} ({date_label} {time_label})".strip()
	notif_desc = f"Lớp {doc.get('student_group') or '-'} · Meet: {meet_link}"
	all_portal_students, all_portal_guardians = _get_student_and_guardian_emails(
		doc.get("student_group"), underage_only_guardians=False
	)
	_create_in_app_notifications(
		([teacher_email] if teacher_email else []) + all_portal_students + all_portal_guardians,
		notif_subject,
		notif_desc,
		"Course Schedule",
		doc.name,
	)

	if not frappe.db.exists("Email Account", {"enable_outgoing": 1}):
		return {"teacher_sent": 0, "student_count": 0, "skipped_no_email_account": True}

	teacher_sent = 0
	if teacher_email:
		subject, html = _render_online_email_html(doc, meet_link, is_teacher=True, is_update=is_update)
		frappe.sendmail(
			recipients=[teacher_email],
			subject=subject,
			message=html,
			delayed=True,
			add_unsubscribe_link=0,
			reference_doctype="Course Schedule",
			reference_name=doc.name,
		)
		teacher_sent = 1

	notify_student_side = sorted(set(student_emails) | set(guardian_emails))
	if notify_student_side:
		subject, html = _render_online_email_html(doc, meet_link, is_teacher=False, is_update=is_update)
		frappe.sendmail(
			recipients=notify_student_side,
			subject=subject,
			message=html,
			delayed=True,
			queue_separately=True,
			add_unsubscribe_link=0,
			reference_doctype="Course Schedule",
			reference_name=doc.name,
		)

	return {
		"teacher_sent": teacher_sent,
		"student_count": len(notify_student_side),
		"skipped_no_email_account": False,
	}


def process_online_course_schedule(
	course_schedule: str,
	force_notify: bool = False,
	raise_on_error: bool = False,
) -> dict:
	"""Tạo/cập nhật link Google Meet và gửi thông báo cho 1 buổi học Online."""
	if not frappe.db.exists("Course Schedule", course_schedule):
		return {"status": "missing"}

	frappe.db.sql("SELECT name FROM `tabCourse Schedule` WHERE name=%s FOR UPDATE", course_schedule)
	doc = frappe.get_doc("Course Schedule", course_schedule)

	if not _is_active_online_session(doc):
		return {"status": "skipped_inactive", "meet_link": doc.get("custom_online_meeting_link") or ""}

	old_hash = (doc.get("custom_online_notified_hash") or "").strip()
	pre_sync_hash = compute_notification_hash(doc)
	has_link = bool((doc.get("custom_online_meeting_link") or "").strip())

	if not force_notify and has_link and pre_sync_hash == old_hash:
		return {"status": "unchanged", "meet_link": doc.get("custom_online_meeting_link"), "teacher_sent": 0, "student_count": 0}

	needs_google_sync = (not has_link) or (bool(doc.get("custom_google_event_id")) and pre_sync_hash != old_hash)
	if needs_google_sync:
		try:
			meet_link = _sync_google_meet_event(doc, raise_on_error=raise_on_error)
		except Exception:
			if raise_on_error:
				raise
			frappe.log_error(title="Ling IELTS Google Meet Sync", message=frappe.get_traceback())
			return {"status": "meet_error", "meet_link": doc.get("custom_online_meeting_link") or ""}
	else:
		meet_link = (doc.get("custom_online_meeting_link") or "").strip()

	if not meet_link:
		return {"status": "no_meet_link", "meet_link": ""}

	new_hash = compute_notification_hash(doc)
	if not force_notify and new_hash == old_hash:
		return {"status": "unchanged", "meet_link": meet_link, "teacher_sent": 0, "student_count": 0}

	is_update = bool(old_hash)
	mail_result = _send_online_notifications(doc, meet_link, is_update=is_update, raise_on_error=raise_on_error)
	if not mail_result.get("skipped_no_email_account"):
		doc.db_set("custom_online_notified_hash", new_hash, update_modified=False)

	return {
		"status": "ok",
		"meet_link": meet_link,
		"teacher_sent": mail_result["teacher_sent"],
		"student_count": mail_result["student_count"],
		"skipped_no_email_account": mail_result.get("skipped_no_email_account", False),
	}


def cancel_online_course_schedule_event(
	course_schedule: str,
	google_calendar: str | None = None,
	google_event_id: str | None = None,
	was_notified: bool = False,
	snapshot: dict | None = None,
) -> dict:
	"""Xóa sự kiện Google Calendar và thông báo nếu buổi học online bị hủy hoặc đổi sang offline."""
	still_exists = bool(frappe.db.exists("Course Schedule", course_schedule))
	doc = None
	if still_exists:
		frappe.db.sql("SELECT name FROM `tabCourse Schedule` WHERE name=%s FOR UPDATE", course_schedule)
		doc = frappe.get_doc("Course Schedule", course_schedule)
		google_calendar = google_calendar or doc.get("custom_google_calendar")
		google_event_id = google_event_id or doc.get("custom_google_event_id")
		was_notified = was_notified or bool(doc.get("custom_online_notified_hash"))
		snapshot = snapshot or {
			"student_group": doc.get("student_group"),
			"instructor": doc.get("instructor"),
			"course": doc.get("course"),
			"schedule_date": doc.get("schedule_date"),
			"from_time": doc.get("from_time"),
			"to_time": doc.get("to_time"),
		}

	if google_calendar and google_event_id:
		try:
			service, account = _get_google_calendar_client(google_calendar)
			service.events().delete(
				calendarId=account.google_calendar_id or "primary",
				eventId=google_event_id,
				sendUpdates="none",
			).execute()
		except Exception as exc:
			if getattr(getattr(exc, "resp", None), "status", None) not in (404, 410):
				frappe.log_error(title="Ling IELTS Google Meet Delete", message=frappe.get_traceback())

	if doc:
		doc.db_set(
			{"custom_google_calendar": "", "custom_google_event_id": "", "custom_online_notified_hash": ""},
			update_modified=False,
		)

	if snapshot:
		date_label = format_date(snapshot.get("schedule_date"))
		time_label = f"{_to_hhmm(snapshot.get('from_time'))} - {_to_hhmm(snapshot.get('to_time'))}"
		teacher_email = _get_instructor_email(snapshot.get("instructor"))
		all_students, all_guardians = _get_student_and_guardian_emails(
			snapshot.get("student_group"), underage_only_guardians=False
		)
		_create_in_app_notifications(
			([teacher_email] if teacher_email else []) + all_students + all_guardians,
			f"Hủy / đổi lịch buổi học Online: {snapshot.get('course') or snapshot.get('student_group') or ''} ({date_label})".strip(),
			f"Lớp {snapshot.get('student_group') or '-'} ({time_label}) đã bị hủy hoặc chuyển hình thức.",
			"Course Schedule" if still_exists else None,
			course_schedule if still_exists else None,
		)

		if was_notified and frappe.db.exists("Email Account", {"enable_outgoing": 1}):
			student_emails, guardian_emails = _get_student_and_guardian_emails(
				snapshot.get("student_group"), underage_only_guardians=True
			)
			notify_student_side = sorted((set(student_emails) | set(guardian_emails)) - ({teacher_email} if teacher_email else set()))
			subject = f"[Hủy/Thay đổi buổi học Online] {snapshot.get('course') or ''} - {snapshot.get('student_group') or ''} ({date_label})"
			html = (
				f"<p>Buổi học Online của lớp <strong>{escape_html(snapshot.get('student_group') or '')}</strong> "
				f"vào ngày <strong>{escape_html(date_label)}</strong> lúc <strong>{escape_html(time_label)}</strong> đã bị hủy hoặc chuyển lịch.</p>"
			)
			ref_dt = "Course Schedule" if still_exists else None
			ref_name = course_schedule if still_exists else None
			if teacher_email:
				frappe.sendmail(recipients=[teacher_email], subject=subject, message=html, delayed=True, add_unsubscribe_link=0, reference_doctype=ref_dt, reference_name=ref_name)
			if notify_student_side:
				frappe.sendmail(recipients=notify_student_side, subject=subject, message=html, delayed=True, queue_separately=True, add_unsubscribe_link=0, reference_doctype=ref_dt, reference_name=ref_name)

	return {"status": "cancelled"}


@frappe.whitelist()
def sync_online_session_now(course_schedule: str, force_notify: int = 1) -> dict:
	"""Nút thao tác nhanh trên form Course Schedule để tạo/lấy link Meet và gửi thông báo ngay."""
	doc = frappe.get_doc("Course Schedule", course_schedule)
	doc.check_permission("write")
	if not _is_active_online_session(doc):
		frappe.throw(_("Chỉ đồng bộ Google Meet cho buổi học có 'Is Online' và trạng thái đang xếp hoặc dạy bù."))
	return process_online_course_schedule(course_schedule, force_notify=bool(cint(force_notify)), raise_on_error=True)


def on_course_schedule_update(doc, method=None):
	"""Hook sau khi tạo/lưu Course Schedule: đẩy job tạo link Meet hoặc hủy lịch cũ."""
	if _is_active_online_session(doc):
		if compute_notification_hash(doc) != (doc.get("custom_online_notified_hash") or "").strip() or not doc.get("custom_online_meeting_link"):
			frappe.enqueue(
				"ling_ielts.ling_online.process_online_course_schedule",
				queue="short",
				enqueue_after_commit=True,
				course_schedule=doc.name,
			)
	elif _should_cancel_online_session(doc):
		frappe.enqueue(
			"ling_ielts.ling_online.cancel_online_course_schedule_event",
			queue="short",
			enqueue_after_commit=True,
			course_schedule=doc.name,
		)


def on_course_schedule_trash(doc, method=None):
	"""Hook khi xóa Course Schedule: dọn Google Calendar event & báo hủy."""
	if not (doc.get("custom_google_event_id") or doc.get("custom_online_notified_hash")):
		return
	frappe.enqueue(
		"ling_ielts.ling_online.cancel_online_course_schedule_event",
		queue="short",
		enqueue_after_commit=True,
		course_schedule=doc.name,
		google_calendar=doc.get("custom_google_calendar"),
		google_event_id=doc.get("custom_google_event_id"),
		was_notified=bool(doc.get("custom_online_notified_hash")),
		snapshot={
			"student_group": doc.get("student_group"),
			"instructor": doc.get("instructor"),
			"course": doc.get("course"),
			"schedule_date": str(doc.get("schedule_date") or ""),
			"from_time": _to_hhmm(doc.get("from_time")),
			"to_time": _to_hhmm(doc.get("to_time")),
		},
	)
