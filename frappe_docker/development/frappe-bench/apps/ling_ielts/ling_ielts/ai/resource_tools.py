from ling_ielts.ai.contracts import result


def search_learning_resources(query="", filters=None, semantic=True, limit=10):
    from ling_ielts.resources.search import search
    data = search(query, filters, semantic, limit)
    return result(data, sources=[{"doctype": "Learning Resource", "name": r["name"]} for r in data["resources"]])


def get_learning_resource(resource):
    from ling_ielts.learning_plans.service import check_resource
    from ling_ielts.api.resources import list_resource_files
    doc = check_resource(resource)
    return result({"name": doc.name, "title": doc.title, "description": doc.description,
        "files": list_resource_files(doc.name)["files"], "scope": "Metadata only, file content was not read."},
        sources=[{"doctype": doc.doctype, "name": doc.name}])


def propose_personal_learning_plan(goal, start_date, end_date):
    from ling_ielts.learning_plans.proposals import propose
    data = propose(goal, start_date, end_date)
    return result(data, sources=data.pop("sources"))


def install(register):
    text = {"type": "string", "maxLength": 2000}
    filters = {"type": "object", "properties": {key: {"type": "string", "maxLength": 200} for key in
        ("name", "title", "resource_type", "skill", "level", "course", "class", "material_type", "assessment_type", "from_date", "to_date", "status")}, "additionalProperties": False}
    register("search_learning_resources", search_learning_resources, ["Learning Resource"],
        {"query": text, "filters": filters, "semantic": {"type": "boolean"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
        "Search manually entered resource metadata, never file content. Respect all explicit user filters; do not silently relax them.", required=[])
    register("get_learning_resource", get_learning_resource, ["Learning Resource"], {"resource": text}, "Read authorized resource metadata and permitted file labels only.")
    register("propose_personal_learning_plan", propose_personal_learning_plan, ["Learning Plan", "Student"],
        {"goal": text, "start_date": {"type": "string", "format": "date"}, "end_date": {"type": "string", "format": "date"}},
        "Student only: generate a proposed future plan for the authenticated student. Not saved. Return review_url for explicit review and save; never invent completion.")
