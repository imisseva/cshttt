import json

import requests

from ling_ielts.ai.config import require_enabled, provider_settings
from ling_ielts.ai.contracts import AgentError

ALLOWED_ENDPOINTS = ("https://api.deepseek.com", "https://api.deepseek.com/v1")


def _request_body(messages, tools, limits, remaining, stream):
    body = {
        "model": provider_settings()["model"],
        "messages": messages,
        "max_tokens": min(limits["max_output_tokens"], remaining),
        "stream": stream,
        "thinking": {"type": "disabled"},
    }
    if stream:
        body["stream_options"] = {"include_usage": True}
    if tools:
        body["tools"] = tools
    return body


def _endpoint():
    provider = provider_settings()
    key = provider["api_key"]
    base = provider["base_url"].rstrip("/")
    if not key or base not in ALLOWED_ENDPOINTS:
        raise AgentError("CONFIGURATION", "DeepSeek credentials or endpoint are not configured.")
    return key, base


def _finish(payload, usage, finish):
    if finish not in ("stop", "tool_calls"):
        raise AgentError("INVALID_LLM_RESPONSE", "The language service returned an incomplete response.")
    if not usage:
        raise AgentError("INVALID_LLM_RESPONSE", "Missing usage information.")
    return payload, {"input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0)}


def _complete_payload(data):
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
            calls.append({"id": call.get("id"), "type": call.get("type"),
                          "function": {"name": function.get("name"), "arguments": function.get("arguments")}})
        ids = [call["id"] for call in calls]
        if (any(not isinstance(value, str) or not value for value in ids)
                or len(ids) != len(set(ids))
                or any(call["type"] != "function" for call in calls)):
            raise AgentError("INVALID_LLM_RESPONSE", "Invalid tool call identifiers.")
        payload["tool_calls"] = calls
    elif not isinstance(message.get("content"), str) or not message["content"].strip():
        raise AgentError("INVALID_LLM_RESPONSE", "The language service returned no answer.")
    return payload, choices[0].get("finish_reason")


def complete(messages, tools, limits, remaining):
    """Call DeepSeek's Chat Completions API over plain HTTPS.

    The OpenAI SDK added ~17s to the first call per worker process in this
    Docker environment; a direct request completes in well under a second.
    """
    require_enabled()
    key, base = _endpoint()
    try:
        response = requests.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            json=_request_body(messages, tools, limits, remaining, stream=False),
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
    payload, finish = _complete_payload(data)
    return _finish(payload, data.get("usage"), finish)


def _publish(callback, text):
    if not callback:
        return
    try:
        callback(text)
    except Exception as exc:
        # A cache/transport hiccup must not abort the stream, but record why partials vanish.
        import frappe

        frappe.logger("ling_ielts.ai.deepseek").error(
            "stream_publish_failed type=%s err=%s", type(exc).__name__, str(exc)[:160]
        )


def stream_complete(messages, tools, limits, remaining, on_content=None):
    """Stream answer tokens to ``on_content``; fall back to a normal call on any problem."""
    try:
        return _stream(messages, tools, limits, remaining, on_content)
    except Exception as exc:
        import frappe

        frappe.logger("ling_ielts.ai.deepseek").error(
            "stream_fallback type=%s err=%s", type(exc).__name__, str(exc)[:160]
        )
        _publish(on_content, "")
        return complete(messages, tools, limits, remaining)


def _stream(messages, tools, limits, remaining, on_content):
    require_enabled()
    key, base = _endpoint()
    try:
        response = requests.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            json=_request_body(messages, tools, limits, remaining, stream=True),
            timeout=limits["llm_timeout"],
            allow_redirects=False,
            stream=True,
        )
    except requests.Timeout:
        raise AgentError("LLM_TIMEOUT", "The language service timed out.") from None
    except requests.RequestException:
        raise AgentError("LLM_FAILURE", "The language service is unavailable.") from None
    if response.status_code >= 400:
        response.close()
        raise AgentError("LLM_FAILURE", "The language service is unavailable.")

    text = []
    tool_calls = {}
    tool_started = False
    usage = None
    finish = None
    try:
        for raw in response.iter_lines(decode_unicode=True):
            if not raw:
                continue
            line = raw if isinstance(raw, str) else raw.decode()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if chunk.get("usage"):
                usage = chunk["usage"]
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                content = delta.get("content")
                if content:
                    text.append(content)
                    if not tool_started:
                        _publish(on_content, "".join(text))
                for call in delta.get("tool_calls") or []:
                    if not tool_started:
                        tool_started = True
                        _publish(on_content, "")
                    index = call.get("index", 0)
                    slot = tool_calls.setdefault(
                        index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                    )
                    if call.get("id"):
                        slot["id"] = call["id"]
                    if call.get("type"):
                        slot["type"] = call["type"]
                    function = call.get("function") or {}
                    if function.get("name"):
                        slot["function"]["name"] += function["name"]
                    if function.get("arguments"):
                        slot["function"]["arguments"] += function["arguments"]
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
    finally:
        response.close()

    answer = "".join(text)
    if tool_calls:
        calls = [tool_calls[index] for index in sorted(tool_calls)]
        ids = [call["id"] for call in calls]
        if (any(not isinstance(value, str) or not value for value in ids)
                or len(ids) != len(set(ids))
                or any(call["type"] != "function" for call in calls)):
            raise AgentError("INVALID_LLM_RESPONSE", "Invalid tool call identifiers.")
        payload = {"role": "assistant", "content": answer or None, "tool_calls": calls}
    else:
        if not answer.strip():
            raise AgentError("INVALID_LLM_RESPONSE", "The language service returned no answer.")
        payload = {"role": "assistant", "content": answer}
    return _finish(payload, usage, finish)