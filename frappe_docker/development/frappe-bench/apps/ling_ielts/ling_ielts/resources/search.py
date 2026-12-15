"""Structured filters and semantic ranking over an authorized candidate set."""
import frappe
from frappe.utils import getdate

from ling_ielts.resources.operations import actor
from ling_ielts.resources.sharing import resource_readable

FILTERS = {"name", "title", "resource_type", "skill", "level", "course", "class", "material_type", "assessment_type", "from_date", "to_date", "status"}
# Ngưỡng cosine distance mặc định khi Settings chưa cấu hình (khoảng 0–2; càng nhỏ càng chặt).
DEFAULT_MAX_DISTANCE = 0.35


def search(query="", filters=None, semantic=False, limit=None, inferred_filters=None):
    actor()
    filters = frappe.parse_json(filters) if isinstance(filters, str) else filters or {}
    inferred_filters = inferred_filters or {}
    if not isinstance(filters, dict) or not isinstance(inferred_filters, dict):
        frappe.throw("Bộ lọc không hợp lệ.")
    # Explicit inputs always win; the model cannot relax them.
    filters = {**inferred_filters, **filters}
    if set(filters) - FILTERS or any(not isinstance(v, str) or len(v) > 200 for v in filters.values()):
        frappe.throw("Bộ lọc chứa trường hoặc giá trị không hợp lệ.")
    if not isinstance(query, str) or len(query) > 2000:
        frappe.throw("Truy vấn không hợp lệ.")
    if filters.get("status", "Published") not in {"Draft", "Published", "Archived"}:
        frappe.throw("Trạng thái bộ lọc không hợp lệ.")
    for key, dt in (("skill", "Learning Skill"), ("level", "Program"), ("course", "Course"),
            ("class", "Student Group"), ("resource_type", "Learning Resource Type"),
            ("material_type", "Learning Material Type"), ("assessment_type", "Assessment Type")):
        if key in filters:
            frappe.get_doc(dt, filters[key]).check_permission("read")
    if "from_date" in filters and "to_date" in filters and getdate(filters["from_date"]) > getdate(filters["to_date"]):
        frappe.throw("Khoảng ngày tìm kiếm không hợp lệ.")
    settings = frappe.get_single("Learning Resource Settings")
    try:
        limit = int(limit or settings.search_default_limit or 10)
    except (ValueError, TypeError):
        frappe.throw("Số kết quả không hợp lệ.")
    if not 1 <= limit <= (settings.search_max_limit or 50):
        frappe.throw("Số kết quả vượt giới hạn.")
    native = {k: v for k, v in filters.items() if k in {"name", "resource_type", "status"}}
    native.setdefault("status", "Published")
    if "title" in filters:
        native["title"] = ["like", "%" + filters["title"] + "%"]
    if "from_date" in filters:
        native["creation"] = [">=", str(getdate(filters["from_date"]))]
    if "to_date" in filters:
        from frappe.utils import add_days
        native.setdefault("creation", ["<", str(add_days(filters["to_date"], 1))])
    rows = frappe.get_list("Learning Resource", filters=native, fields=["name"], order_by="modified desc", limit=0)
    docs = []
    for row in rows:
        doc = frappe.get_doc("Learning Resource", row.name)
        if not resource_readable(doc):
            continue
        if "to_date" in filters and getdate(doc.creation) > getdate(filters["to_date"]):
            continue
        if any(key in filters and filters[key] not in {r.get(column) for r in doc.get(table, [])}
               for key, table, column in (("skill", "skills", "skill"), ("level", "levels", "level"),
                    ("course", "courses", "course"), ("class", "classes", "class"))):
            continue
        if any(key in filters and not frappe.db.exists(dt, {"resource": doc.name, key: filters[key]})
               for key, dt in (("material_type", "Learning Material"), ("assessment_type", "Assessment Resource"))):
            continue
        docs.append(doc)
    mode, warning, distances = "structured", None, {}
    if semantic and query.strip() and docs:
        from ling_ielts.resources.embedding import embed
        from ling_ielts.resources import vector_repository as vectors
        try:
            values = embed(query, "RETRIEVAL_QUERY")
            ranks = vectors.rank(values, [d.name for d in docs], len(docs))
            by_name = {d.name: d for d in docs}
            distances = {r.resource_id: float(r.distance) for r in ranks}
            embedded = [by_name[r.resource_id] for r in ranks if r.content_hash == by_name[r.resource_id].metadata_hash]
            # Ngưỡng distance: chỉ giữ tài liệu đủ liên quan; tài liệu vượt ngưỡng bị loại hẳn.
            cutoff = float(settings.get("search_max_distance") or DEFAULT_MAX_DISTANCE)
            relevant = [doc for doc in embedded if distances[doc.name] <= cutoff]
            pending = [doc for doc in docs if doc.name not in {x.name for x in embedded}]
            docs = relevant + pending
            mode = "semantic"
            if pending:
                warning = "Một số tài liệu chưa có embedding; được xếp sau kết quả semantic."
        except ValueError:
            warning = "Semantic chưa khả dụng; đang hiển thị kết quả có cấu trúc."
    if mode == "structured" and query.strip():
        terms = query.casefold().split()
        docs = [d for d in docs if any(t in (d.title + " " + (d.description or "")).casefold() for t in terms)]
    result = []
    for doc in docs[:limit]:
        doc.check_permission("read")
        if not resource_readable(doc):
            continue
        result.append({
            "name": doc.name,
            "title": doc.title,
            "description": doc.description,
            "resource_type": doc.resource_type,
            "status": doc.status,
            "skills": [r.skill for r in doc.get("skills", []) if r.skill],
            "levels": [r.level for r in doc.get("levels", []) if r.level],
            "courses": [r.course for r in doc.get("courses", []) if r.course],
            "distance": distances.get(doc.name),
        })
    return {"resources": result, "total": len(docs), "mode": mode, "warning": warning, "limit": limit,
        "filters": filters, "scope": "Metadata only; no file contents were read."}
