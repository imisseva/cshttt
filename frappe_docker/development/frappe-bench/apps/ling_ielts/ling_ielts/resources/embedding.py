"""Metadata-only Gemini integration; no file content is accessed."""
import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar

import frappe
import requests
from frappe.utils import now_datetime

from ling_ielts.resources import vector_repository as vectors

_writing = ContextVar("ling_embedding_write", default=False)


@contextmanager
def writing():
    token = _writing.set(True)
    try:
        yield
    finally:
        _writing.reset(token)


def metadata(doc):
    kind = frappe.db.get_value("Learning Resource Type", doc.resource_type, "resource_kind") or ""
    subtype = frappe.db.get_value(kind, {"resource": doc.name}, "material_type" if kind == "Learning Material" else "assessment_type") if doc.name and kind in {"Learning Material", "Assessment Resource"} else None
    if subtype:
        subtype = frappe.db.get_value("Learning Material Type" if kind == "Learning Material" else "Assessment Type", subtype, "type_name") or subtype
    return json.dumps({"schema": 1, "title": doc.title, "description": doc.description or "",
        "skills": sorted(frappe.db.get_value("Learning Skill", r.skill, "type_name") or r.skill for r in doc.skills),
        "levels": sorted(frappe.db.get_value("Program", r.level, "program_name") or r.level for r in doc.levels),
        "type": subtype or "", "kind": kind}, ensure_ascii=False, sort_keys=True)


def digest(doc):
    return hashlib.sha256(metadata(doc).encode()).hexdigest()


def before_validate(doc, method=None):
    if _writing.get():
        return
    previous = doc.get_doc_before_save()
    if previous:
        # Trường embedding do backend sở hữu: luôn dùng giá trị đã lưu trong DB,
        # bỏ qua giá trị (có thể cũ do job async cập nhật sau khi form mở) client gửi lên.
        for key in ("embedding_status", "metadata_hash", "embedding_updated_at", "embedding_error"):
            doc.set(key, previous.get(key))
    value = digest(doc)
    doc.metadata_hash = value
    if not previous or value != previous.metadata_hash or previous.status != doc.status:
        doc.embedding_status = "Pending"
        doc.embedding_error = None


def configured():
    settings = frappe.get_single("Learning Resource Settings")
    return bool(settings.embedding_enabled and settings.get_password("gemini_api_key", raise_exception=False))


def embed(text, task):
    if not configured():
        raise ValueError("EMBEDDING_NOT_CONFIGURED")
    if task not in {"RETRIEVAL_QUERY", "RETRIEVAL_DOCUMENT"} or not isinstance(text, str) or not 1 <= len(text) <= 24000:
        raise ValueError("INVALID_EMBEDDING_INPUT")
    from ling_ielts.resources.operations import throttle
    try:
        throttle("embedding", 10)
    except frappe.ValidationError:
        raise ValueError("EMBEDDING_RATE_LIMIT") from None
    key = frappe.get_single("Learning Resource Settings").get_password("gemini_api_key")
    try:
        response = requests.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent",
            headers={"x-goog-api-key": key}, json={"model": "models/" + vectors.MODEL,
            "content": {"parts": [{"text": text}]}, "taskType": task, "outputDimensionality": vectors.DIMENSION}, timeout=25, allow_redirects=False)
        response.raise_for_status()
        values = response.json()["embedding"]["values"]
        vectors.validate_vector(values)
        return values
    except (requests.RequestException, KeyError, ValueError, TypeError):
        raise ValueError("EMBEDDING_PROVIDER_FAILURE") from None


def on_update(doc, method=None):
    if _writing.get():
        return
    if doc.status != "Published" or doc.embedding_status == "Pending":
        vectors.deactivate(doc.name)
    if doc.status == "Published" and doc.embedding_status == "Pending" and configured():
        frappe.enqueue("ling_ielts.resources.embedding.run", resource=doc.name, expected_hash=doc.metadata_hash,
            queue="short", timeout=90, enqueue_after_commit=True)


def run(resource, expected_hash):
    try:
        doc = frappe.get_doc("Learning Resource", resource)
    except frappe.DoesNotExistError:
        return
    if doc.status != "Published" or digest(doc) != expected_hash or doc.embedding_status == "Completed":
        return
    try:
        values = embed(metadata(doc), "RETRIEVAL_DOCUMENT")  # no DB write/row lock during HTTP
        error = None
    except ValueError as exc:
        values, error = None, str(exc)
    try:
        doc = frappe.get_doc("Learning Resource", resource, for_update=True)
    except frappe.DoesNotExistError:
        return
    if not doc or doc.status != "Published" or digest(doc) != expected_hash:
        return
    if values is not None:
        vectors.upsert(doc, values, expected_hash)
    else:
        vectors.deactivate(resource)
    with writing():
        doc.embedding_status = "Completed" if values is not None else "Failed"
        doc.embedding_error = error
        doc.embedding_updated_at = now_datetime()
        doc.save()


def on_trash(doc, method=None):
    vectors.delete(doc.name)


def refresh_metadata(doc, method=None):
    """Recalculate dependent metadata after subtype/catalog edits using normal ORM."""
    if frappe.flags.in_migrate:
        return
    if doc.doctype in {"Learning Material", "Assessment Resource"}:
        resources = [doc.resource]
    else:
        resources = frappe.get_all("Learning Resource", pluck="name")
    for name in resources:
        resource = frappe.get_doc("Learning Resource", name)
        if resource.status == "Published" and digest(resource) != resource.metadata_hash:
            resource.save()
