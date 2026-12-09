import json


class AgentError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


def result(data=None, error=None, missing=None, sources=None, truncated=False):
    return {"success": error is None, "data": data or {}, "error": error,
            "metadata": {"missing_data": missing or [], "sources": sources or [], "truncated": truncated}}


def validate_result(value):
    if not isinstance(value, dict) or not isinstance(value.get("success"), bool):
        raise AgentError("INVALID_RESULT", "Tool returned an invalid result.")
    if not isinstance(value.get("data"), dict) or not isinstance(value.get("metadata"), dict):
        raise AgentError("INVALID_RESULT", "Tool returned an invalid result.")
    if not isinstance(value["metadata"].get("missing_data"), list):
        raise AgentError("INVALID_RESULT", "Tool returned an invalid result.")
    json.dumps(value)
    return value
