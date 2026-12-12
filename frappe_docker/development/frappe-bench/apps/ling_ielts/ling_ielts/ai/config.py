import frappe

DEFAULTS = {
    "max_rounds": 4, "max_tool_calls": 12, "parallel_tools": 3,
    "tool_timeout": 15, "llm_timeout": 30, "turn_timeout": 180,
    "history_messages": 20, "context_budget": 16000,
    "max_output_tokens": 2000, "turn_output_budget": 6000,
    "rows_limit": 200, "requests_per_minute": 10,
}


def settings():
    result = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        value = frappe.conf.get("ling_ai_" + key, default)
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= default * 4:
            frappe.throw("Invalid AI limit configuration.")
        result[key] = value
    result["parallel_tools"] = min(result["parallel_tools"], 3)
    return result


def provider_settings():
    """Secret values are backend-only; native Password storage is encrypted."""
    doc = frappe.get_single("Ling AI Settings") if frappe.db.exists("DocType", "Ling AI Settings") else None
    key = doc.get_password("api_key", raise_exception=False) if doc and doc.api_key else None
    return {"enabled": bool((doc and doc.enabled) or frappe.conf.get("ling_ai_enabled")),
            "api_key": key or frappe.conf.get("ling_ai_api_key"),
            "base_url": "https://api.deepseek.com" if key else frappe.conf.get("ling_ai_base_url", "https://api.deepseek.com"),
            "model": doc.model if key and doc.model else frappe.conf.get("ling_ai_model", "deepseek-flash")}


def require_enabled():
    if not provider_settings()["enabled"]:
        frappe.throw("Trợ lý AI chưa được bật. Quản trị hệ thống cần cấu hình Cài đặt AI.")
