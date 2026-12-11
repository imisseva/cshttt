# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_time


class InstructorAvailability(Document):
	def validate(self):
		if not self.available_date and not self.day_of_week:
			frappe.throw(_("Hãy chọn Thứ trong tuần hoặc Ngày có thể dạy."))
		if self.from_time and self.to_time and get_time(self.from_time) >= get_time(self.to_time):
			frappe.throw(_("Giờ kết thúc phải sau giờ bắt đầu."))
