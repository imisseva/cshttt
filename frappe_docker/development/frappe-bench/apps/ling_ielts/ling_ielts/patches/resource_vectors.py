import frappe


def execute():
    from ling_ielts.resources.vector_repository import migrate
    migrate()
    settings = frappe.get_single("Learning Resource Settings")
    settings.embedding_model = "gemini-embedding-001"
    settings.embedding_dimension = 768
    settings.search_default_limit = settings.search_default_limit or 10
    settings.search_max_limit = settings.search_max_limit or 50
    settings.save()
