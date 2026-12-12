import requests

from ling_ielts.ai.config import require_enabled, provider_settings
from ling_ielts.ai.contracts import AgentError

ALLOWED_ENDPOINTS = ("https://api.deepseek.com", "https://api.deepseek.com/v1")


def complete(messages, tools, limits, remaining):
    """Call DeepSeek's Chat Completions API over plain HTTPS.

    The OpenAI SDK added ~17s to the first call per worker process in this
    Docker environment; a direct request completes in well under a second.
    """
    require_enabled()
    provider = provider_settings()
    key = provider["api_key"]
    base = provider["base_url"].rstrip("/")
    if not key or base not in ALLOWED_ENDPOINTS:
        raise AgentError("CONFIGURATION", "DeepSeek credentials or endpoint are not configured.")

    body = {
        "model": provider["model"],
        "messages": messages,
        "max_tokens": min(limits["max_output_tokens"], remaining),
        "stream": False,
        "thinking": {"type": "disabled"},
    }
    if tools:
        body["tools"] = tools

    try:
        response = requests.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            json=body,
            timeout=limits["llm_timeout"],
            allow_redirects=False,
        )
    except requests.Timeout:
        raise AgentError("LLM_TIMEOUT", "The language service timed out.") from None
    except requests.RequestException:
        raise AgentError("LLM_FAILURE", "The language service is unavailable.") from None

    if response.status_code >= 400:
        raise AgentError("LLM_FAILURE", "The language service is unavailable.")
    try:
        data = response.json()
    except ValueError:
        raise AgentError("INVALID_LLM_RESPONSE", "The language service returned an invalid response.")

    choices = data.get("choices") or []
    if not choices or choices[0].get("finish_reason") not in ("stop", "tool_calls"):
        raise AgentError("INVALID_LLM_RESPONSE", "The language service returned an incomplete response.")

    message = choices[0].get("message") or {}
    payload = {"role": "assistant", "content": message.get("content")}
    tool_calls = message.get("tool_calls") or []
    if tool_calls:
        calls = []
        for call in tool_calls:
            function = call.get("function") or {}
            calls.append({
                "id": call.get("id"),
                "type": call.get("type"),
                "function": {"name": function.get("name"), "arguments": function.get("arguments")},
            })
        ids = [call["id"] for call in calls]
        if (any(not isinstance(value, str) or not value for value in ids)
                or len(ids) != len(set(ids))
                or any(call["type"] != "function" for call in calls)):
            raise AgentError("INVALID_LLM_RESPONSE", "Invalid tool call identifiers.")
        payload["tool_calls"] = calls
    elif not isinstance(message.get("content"), str) or not message["content"].strip():
        raise AgentError("INVALID_LLM_RESPONSE", "The language service returned no answer.")

    usage = data.get("usage")
    if not usage:
        raise AgentError("INVALID_LLM_RESPONSE", "Missing usage information.")
    return payload, {"input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0)}