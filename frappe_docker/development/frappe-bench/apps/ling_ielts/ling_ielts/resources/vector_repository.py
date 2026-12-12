"""Only module allowed to issue MariaDB-specific vector SQL. No business CRUD."""
import json
import math

import frappe

DIMENSION = 768
MODEL = "gemini-embedding-001"
TABLE = "ling_ielts_resource_vector"


def validate_vector(values):
    if not isinstance(values, list) or len(values) != DIMENSION or any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values
    ) or not any(values):
        raise ValueError("INVALID_VECTOR")
    return json.dumps(values, allow_nan=False)


def migrate():
    frappe.db.sql("""CREATE TABLE IF NOT EXISTS ling_ielts_resource_vector (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
        resource_id VARCHAR(140) NOT NULL UNIQUE, resource_type VARCHAR(140) NOT NULL,
        embedding VECTOR(768) NOT NULL, model VARCHAR(140) NOT NULL,
        dimension INT NOT NULL, content_hash CHAR(64) NOT NULL,
        metadata_schema_version INT NOT NULL DEFAULT 1, is_active TINYINT NOT NULL DEFAULT 0,
        created_at DATETIME(6) NOT NULL, modified_at DATETIME(6) NOT NULL,
        VECTOR INDEX resource_embedding (embedding) DISTANCE=cosine
    ) ENGINE=InnoDB""")


def upsert(resource, values, content_hash):
    encoded = validate_vector(values)
    frappe.db.sql("""INSERT INTO ling_ielts_resource_vector
        (resource_id, resource_type, embedding, model, dimension, content_hash, is_active, created_at, modified_at)
        VALUES (%s,%s,VEC_FromText(%s),%s,%s,%s,%s,NOW(6),NOW(6))
        ON DUPLICATE KEY UPDATE resource_type=VALUES(resource_type), embedding=VALUES(embedding),
        model=VALUES(model), dimension=VALUES(dimension), content_hash=VALUES(content_hash),
        is_active=VALUES(is_active), modified_at=NOW(6)""",
        (resource.name, resource.resource_type, encoded, MODEL, DIMENSION, content_hash, int(resource.status == "Published")))


def deactivate(name):
    frappe.db.sql("UPDATE ling_ielts_resource_vector SET is_active=0 WHERE resource_id=%s", (name,))


def delete(name):
    frappe.db.sql("DELETE FROM ling_ielts_resource_vector WHERE resource_id=%s", (name,))


def rank(values, authorized_ids, limit):
    if not authorized_ids:
        return []
    encoded = validate_vector(values)
    return frappe.db.sql("""SELECT resource_id, content_hash,
        VEC_DISTANCE_COSINE(embedding,VEC_FromText(%s)) AS distance
        FROM ling_ielts_resource_vector WHERE is_active=1 AND model=%s AND dimension=%s
        AND resource_id IN %s ORDER BY distance ASC, resource_id ASC LIMIT %s""",
        (encoded, MODEL, DIMENSION, tuple(authorized_ids), limit), as_dict=True)


def explain(values):
    return frappe.db.sql("""EXPLAIN SELECT resource_id FROM ling_ielts_resource_vector
        ORDER BY VEC_DISTANCE_COSINE(embedding,VEC_FromText(%s)) LIMIT 10""",
        (validate_vector(values),), as_dict=True)


def inspect(name):
    rows = frappe.db.sql("SELECT resource_id, model, dimension, content_hash, is_active FROM ling_ielts_resource_vector WHERE resource_id=%s", (name,), as_dict=True)
    return rows[0] if rows else None


def count():
    return frappe.db.sql("SELECT COUNT(*) FROM ling_ielts_resource_vector")[0][0]
