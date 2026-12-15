"""Initial Fee Category records, seeded once by the standard post-model-sync patch."""
import frappe

DEFAULT_FEE_CATEGORIES = (
    ("Học phí", "Khoản thu học phí khóa học"),
    ("Phụ thu", "Khoản phụ thu ngoài học phí"),
    ("Phụ thu chuyển cấp", "Khoản phụ thu chênh lệch khi học viên chuyển cấp độ"),
)


def execute():
    if not frappe.db.exists("Item Group", "Fee Component"):
        return
    for name, description in DEFAULT_FEE_CATEGORIES:
        if frappe.db.exists("Fee Category", name):
            continue
        frappe.get_doc(
            {
                "doctype": "Fee Category",
                "category_name": name,
                "description": description,
            }
        ).insert(ignore_permissions=True)
