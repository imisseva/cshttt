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


def require_enabled():
    if not frappe.conf.get("ling_ai_enabled"):
        frappe.throw("AI assistance is not enabled on this site.")
