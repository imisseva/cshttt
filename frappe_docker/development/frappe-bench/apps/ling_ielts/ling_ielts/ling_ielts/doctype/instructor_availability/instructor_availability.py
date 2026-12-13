import frappe
from frappe.model.document import Document
from frappe.utils import get_time, getdate


class InstructorAvailability(Document):
    def validate(self):
        if not self.slots:
            # Keep single-window imports and older API clients working.
            if not (self.available_date or self.day_of_week):
                frappe.throw("Hãy thêm ít nhất một khung giờ rảnh.")
            if not self.from_time or not self.to_time or get_time(self.from_time) >= get_time(self.to_time):
                frappe.throw("Hãy nhập đủ giờ và chọn giờ kết thúc sau giờ bắt đầu.")
            return

        if not self.program:
            frappe.throw("Hãy chọn cấp độ có thể dạy.")
        windows = {}
        summary = []
        for row in self.slots:
            if bool(row.day_of_week) == bool(row.available_date):
                frappe.throw(f"Dòng {row.idx} cần chọn đúng một thứ hoặc một ngày cụ thể.")
            key = row.day_of_week or getdate(row.available_date).strftime("%d/%m/%Y")
            if row.all_day:
                row.from_time = row.to_time = None
                start, end = get_time("00:00:00"), get_time("23:59:59")
                label = "cả ngày"
            else:
                if row.from_time in (None, "") or row.to_time in (None, ""):
                    frappe.throw(f"Dòng {row.idx} cần nhập đủ giờ hoặc chọn Cả ngày.")
                start, end = get_time(row.from_time), get_time(row.to_time)
                if start >= end:
                    frappe.throw(f"Dòng {row.idx} cần giờ kết thúc sau giờ bắt đầu.")
                label = f"{start:%H:%M}–{end:%H:%M}"
            for lo, hi, idx in windows.setdefault(key, []):
                if start < hi and end > lo:
                    frappe.throw(f"Khung giờ dòng {row.idx} trùng với dòng {idx}.")
            windows[key].append((start, end, row.idx))
            summary.append(f"{key} {label}")
        self.slot_summary = " · ".join(summary)
        self.available_date = self.day_of_week = self.from_time = self.to_time = None
