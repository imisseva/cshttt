"""Bootstrap for the same assistant UI across Desk and learner Portal."""
import frappe
from ling_ielts.ai.security import actor
from ling_ielts.role_access import persona


@frappe.whitelist()
def bootstrap():
    user = actor()
    kind = persona()
    from ling_ielts.ai.config import provider_settings
    provider = provider_settings()
    ready = bool(provider["enabled"] and provider["api_key"])
    return {"user": user, "persona": kind,
            "ai_ready": ready, "ai_message": "AI sẵn sàng" if ready else "Quản trị hệ thống cần cấu hình và bật dịch vụ AI. Bạn vẫn có thể xem lịch sử hội thoại.",
            "can_configure": user == "Administrator" or "System Manager" in frappe.get_roles(),
            "reports_enabled": bool(frappe.conf.get("ling_learning_reports_enabled"))}
