"""Explicit local setup; not an automatic migration or a yearly calendar generator."""
from datetime import timedelta
from pathlib import Path
import json
import frappe
from frappe.utils import getdate

NAME = "Ling IELTS - Nghỉ lễ Việt Nam 2026-2027"
SOURCES = [
    "https://xaydungchinhsach.chinhphu.vn/lich-nghi-tet-nghi-le-2027-119261115134738791.htm",
    "https://xaydungchinhsach.chinhphu.vn/ngay-24-11-hang-nam-la-ngay-van-hoa-viet-nam-nguoi-lao-dong-duoc-nghi-huong-nguyen-luong-119260113152642414.htm",
]
# Official holiday windows, including adjacent/compensatory days explicitly
# announced for these windows. Ordinary weekly Saturdays/Sundays are not added.
PERIODS = [
    ("2026-11-24", "2026-11-24", "Ngày Văn hóa Việt Nam"),
    ("2027-01-01", "2027-01-03", "Tết Dương lịch - kỳ nghỉ công bố"),
    ("2027-02-04", "2027-02-10", "Tết Nguyên đán Đinh Mùi - gồm ngày nghỉ bù"),
    ("2027-04-16", "2027-04-18", "Giỗ Tổ Hùng Vương - kỳ nghỉ công bố"),
    ("2027-04-30", "2027-05-03", "Chiến thắng 30/4 và Quốc tế Lao động - gồm nghỉ bù"),
    ("2027-07-27", "2027-07-27", "Ngày Tổ quốc tri ân - Thương binh, liệt sĩ"),
    ("2027-09-02", "2027-09-05", "Quốc khánh - kỳ nghỉ công bố"),
    ("2027-11-24", "2027-11-24", "Ngày Văn hóa Việt Nam"),
]


def apply():
    frappe.only_for("System Manager")
    from erpnext import get_default_company
    company = get_default_company()
    if not company:
        frappe.throw("Cần chọn công ty mặc định của Education.")
    backup = Path(frappe.get_site_path("private", "code_backups", "teaching_calendar_before_v1.json"))
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        backup.write_text(json.dumps({"company": company, "default_holiday_list":
            frappe.db.get_value("Company", company, "default_holiday_list"), "sources": SOURCES}, ensure_ascii=False), encoding="utf8")
    calendar = frappe.get_doc("Holiday List", NAME) if frappe.db.exists("Holiday List", NAME) else frappe.get_doc({
        "doctype": "Holiday List", "holiday_list_name": NAME, "from_date": "2026-10-01", "to_date": "2027-12-31"})
    dates = {getdate(row.holiday_date) for row in calendar.holidays}
    for start, end, description in PERIODS:
        day = getdate(start)
        while day <= getdate(end):
            if day not in dates:
                calendar.append("holidays", {"holiday_date": day, "description": description, "weekly_off": 0})
                dates.add(day)
            day += timedelta(days=1)
    calendar.save()
    frappe.db.set_value("Company", company, "default_holiday_list", NAME)
    frappe.clear_document_cache("Company", company)
    frappe.db.commit()
    conflicts = frappe.get_all("Course Schedule", filters={"schedule_date": ["in", sorted(dates)], "docstatus": ["!=", 2]}, pluck="name")
    return {"calendar": NAME, "company": company, "holiday_dates": len(dates), "existing_sessions_on_holidays": len(conflicts), "sources": SOURCES}
