import frappe

from ling_ielts.ai.config import require_enabled
from ling_ielts.ai.contracts import AgentError


def complete(messages, tools, limits, remaining):
    from openai import OpenAI, APITimeoutError, APIError
    require_enabled()
    key = frappe.conf.get("ling_ai_api_key")
    url = frappe.conf.get("ling_ai_base_url", "https://api.deepseek.com")
    if not key or url.rstrip("/") not in ("https://api.deepseek.com", "https://api.deepseek.com/v1"):
        raise AgentError("CONFIGURATION", "DeepSeek credentials or endpoint are not configured.")
    model = frappe.conf.get("ling_ai_model", "deepseek-flash")
    try:
        with OpenAI(api_key=key, base_url=url, timeout=limits["llm_timeout"], max_retries=0) as client:
            response = client.chat.completions.create(model=model, messages=messages,
                tools=tools or None, max_tokens=min(limits["max_output_tokens"], remaining),
                extra_body={"thinking": {"type": "disabled"}}, stream=False)
    except APITimeoutError:
        raise AgentError("LLM_TIMEOUT", "The language service timed out.") from None
    except APIError:
        raise AgentError("LLM_FAILURE", "The language service is unavailable.") from None
    if not response.choices or response.choices[0].finish_reason not in ("stop", "tool_calls"):
        raise AgentError("INVALID_LLM_RESPONSE", "The language service returned an incomplete response.")
    message = response.choices[0].message
    payload = {"role": "assistant", "content": message.content}
    if message.tool_calls:
        payload["tool_calls"] = [call.model_dump(include={"id", "type", "function"}) for call in message.tool_calls]
        ids = [call["id"] for call in payload["tool_calls"]]
        if len(ids) != len(set(ids)) or any(c["type"] != "function" for c in payload["tool_calls"]):
            raise AgentError("INVALID_LLM_RESPONSE", "Invalid tool call identifiers.")
    elif not isinstance(message.content, str) or not message.content.strip():
        raise AgentError("INVALID_LLM_RESPONSE", "The language service returned no answer.")
    usage = response.usage
    if not usage:
        raise AgentError("INVALID_LLM_RESPONSE", "Missing usage information.")
    return payload, {"input_tokens": usage.prompt_tokens, "output_tokens": usage.completion_tokens}
