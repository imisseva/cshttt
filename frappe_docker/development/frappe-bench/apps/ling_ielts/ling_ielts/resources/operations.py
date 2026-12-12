import time

import frappe


def throttle(operation, limit=10):
    key = "ling-resource:" + operation + ":" + frappe.session.user + ":" + str(int(time.time() // 60))
    count = frappe.cache.incr(key)
    if count == 1:
        frappe.cache.expire(key, 65)
    if count > limit:
        frappe.throw("Đã đạt giới hạn yêu cầu. Vui lòng thử lại sau một phút.", frappe.ValidationError)


def actor():
    from ling_ielts.ai.security import actor as current_actor
    return current_actor()
