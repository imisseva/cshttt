"""Integration of real vector SQL, resource ACLs and personal plans.

Provider calls are mocked explicitly; these are not live Gemini/DeepSeek tests.
"""
import json
import time
import uuid
from unittest.mock import patch

import frappe
from frappe.share import add, set_permission

from ling_ielts.tests import test_resource_sharing as fixtures
from ling_ielts.resources import vector_repository as vectors, embedding
from ling_ielts.resources.search import search
from ling_ielts.learning_plans import service
from ling_ielts.api import learning_plans as api


class TestLearningFeatures(fixtures.TestResourceSharing):
    # Inherits the 17 sharing regressions with real Student/Guardian/group fixtures.
    def vector(self, index=0):
        return [1.0 if i == index else 0.0 for i in range(768)]

    def payload(self):
        return {"title": "Writing practice", "description": "A personal goal", "start_date": "2026-12-12",
            "end_date": "2026-12-30", "status": "Active", "items": [{"title": "Practice arguments",
            "planned_date": "2026-12-15", "status": "Not Started", "resources": [self.resource.name]}]}

    def as_student(self):
        self.grant(); frappe.set_user(self.learner)

    def test_vector_round_trip_transaction_and_ranking(self):
        vectors.upsert(self.resource, self.vector(), self.resource.metadata_hash)
        rows = vectors.rank(self.vector(), [self.resource.name], 10)
        self.assertEqual(rows[0].resource_id, self.resource.name)
        self.assertAlmostEqual(rows[0].distance, 0)
        frappe.db.savepoint("vector_probe")
        vectors.delete(self.resource.name)
        self.assertIsNone(vectors.inspect(self.resource.name))
        frappe.db.rollback(save_point="vector_probe")
        self.assertIsNotNone(vectors.inspect(self.resource.name))

    def test_vector_validation(self):
        for value in [[0.0]*768, [1.0], [float('nan')]*768, [True]*768]:
            with self.assertRaises(ValueError): vectors.validate_vector(value)

    def test_embedding_job_completion_duplicate_and_stale(self):
        value = self.resource.metadata_hash
        with patch.object(embedding, "embed", return_value=self.vector()) as provider:
            embedding.run(self.resource.name, value)
            embedding.run(self.resource.name, value)
            self.assertEqual(provider.call_count, 1)
        self.resource.reload()
        self.assertEqual(self.resource.embedding_status, "Completed")
        self.assertEqual(vectors.inspect(self.resource.name).is_active, 1)
        self.resource.description = "Changed metadata"; self.resource.save()
        with patch.object(embedding, "embed") as provider:
            embedding.run(self.resource.name, value)
            provider.assert_not_called()
        self.assertEqual(vectors.inspect(self.resource.name).is_active, 0)

    def test_metadata_change_during_embedding_cannot_overwrite(self):
        expected = self.resource.metadata_hash
        def delayed(text, task):
            doc = frappe.get_doc("Learning Resource", self.resource.name)
            doc.description = "Newer input"; doc.save()
            return self.vector()
        with patch.object(embedding, "embed", side_effect=delayed):
            embedding.run(self.resource.name, expected)
        self.assertIsNone(vectors.inspect(self.resource.name))

    def test_embedding_failure_does_not_block_ordinary_save(self):
        with patch.object(embedding, "embed", side_effect=ValueError("EMBEDDING_PROVIDER_FAILURE")):
            embedding.run(self.resource.name, self.resource.metadata_hash)
        self.resource.reload()
        self.assertEqual(self.resource.embedding_status, "Failed")
        self.resource.description = "Still editable"; self.resource.save()

    def test_structured_search_filters_and_explicit_precedence(self):
        self.as_student()
        result = search("", {"name": self.resource.name}, inferred_filters={"name": "other"})
        self.assertEqual(result["resources"][0]["name"], self.resource.name)
        self.assertEqual(search("", {"title": "absent"})["resources"], [])
        with self.assertRaises(frappe.ValidationError): search("", {"sql": "SELECT *"})

    def test_semantic_search_acl_and_degraded_mode(self):
        vectors.upsert(self.resource, self.vector(), self.resource.metadata_hash)
        self.as_student()
        with patch.object(embedding, "embed", return_value=self.vector()):
            result = search("bất kỳ từ đồng nghĩa", semantic=True)
        self.assertEqual(result["mode"], "semantic")
        self.assertIn(self.resource.name, [r["name"] for r in result["resources"]])
        frappe.set_user(self.outsider)
        with patch.object(embedding, "embed"):
            self.assertNotIn(self.resource.name, [r["name"] for r in search("private", semantic=True)["resources"]])
        frappe.set_user(self.learner)
        with patch.object(embedding, "embed", side_effect=ValueError("NO_KEY")):
            result = search("Share", semantic=True)
        self.assertEqual(result["mode"], "structured")
        self.assertTrue(result["warning"])

    def test_plan_manual_crud_and_parent_read_only(self):
        self.as_student()
        result = api.save_plan(self.payload())
        plan = api.get_plan(result["name"])
        self.assertEqual(plan["student"], self.student.name)
        self.assertEqual(plan["created_by_type"], "Student")
        self.assertEqual(len(plan["items"]), 1)
        frappe.set_user(self.parent)
        self.assertFalse(api.get_plan(result["name"])["can_edit"])
        with self.assertRaises(frappe.PermissionError): api.save_plan(self.payload(), result["name"])
        frappe.set_user(self.learner)
        data = self.payload(); data["items"][0]["status"] = "Completed"; data["status"] = "Completed"
        api.save_plan(data, result["name"])
        api.delete_plan(result["name"])
        self.assertFalse(frappe.db.exists("Learning Plan", result["name"]))

    def test_cross_student_plan_access_and_share_denied(self):
        self.as_student(); result = api.save_plan(self.payload())
        frappe.set_user(self.outsider)
        with self.assertRaises(frappe.PermissionError): api.get_plan(result["name"])
        self.assertNotIn(result["name"], [p.name for p in api.list_plans()["plans"]])
        frappe.set_user("Administrator")
        with self.assertRaises(frappe.PermissionError): add("Learning Plan", result["name"], user=self.outsider)

    def test_plan_cannot_forge_student_or_use_unshared_resource(self):
        self.as_student()
        data = self.payload(); data["student"] = self.other_student.name
        with self.assertRaises(frappe.ValidationError): api.save_plan(data)
        frappe.set_user(self.outsider)
        with self.assertRaises(frappe.PermissionError): api.save_plan(self.payload())

    def test_saved_plan_does_not_preserve_revoked_resource_access(self):
        self.as_student(); result = api.save_plan(self.payload())
        frappe.set_user(self.teacher)
        set_permission("Learning Resource", self.resource.name, self.learner, "read", 0)
        # Với class-scope, phải gỡ học viên khỏi lớp mới thực sự cắt quyền đọc.
        frappe.set_user("Administrator")
        self.group.reload()
        self.group.set("students", [])
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        frappe.set_user(self.learner)
        step = api.get_plan(result["name"])["items"][0]
        self.assertEqual(step["resources"], [])
        self.assertEqual(step["unavailable_resources"], 1)

    def test_resource_deletion_preserves_plan_references(self):
        self.as_student(); api.save_plan(self.payload())
        frappe.set_user(self.teacher)
        with self.assertRaises(frappe.LinkExistsError): self.resource.delete()

    def test_ielts_plan_target(self):
        from ling_ielts.learning_plans.levels import infer_target
        rows = [frappe._dict(name=f"IELTS {i}.0-{i+1}.0", custom_ielts_upper_band=i+1) for i in (6, 7)]
        for goal, expected in [
            ("Tăng từ 6.2 lên 7.0", rows[0].name),
            ("IELTS 7,5 trong 3 tháng", rows[1].name),
            ("Mục tiêu IELTS 7.0–8.0", rows[1].name),
            ("Hiện tại band 6.5, muốn học Writing", ""),
            ("Luyện Reading 3-4 buổi", ""),
        ]:
            self.assertEqual(infer_target(goal, rows), expected)

    def test_ai_proposal_needs_review_and_is_user_bound(self):
        from ling_ielts.learning_plans import proposals
        self.as_student()
        data = self.payload(); data["status"] = "Draft"
        with patch("ling_ielts.ai.deepseek.complete", return_value=({"content":json.dumps(data)},{})), \
             patch("ling_ielts.ai.config.provider_settings", return_value={"model":"mock-test-only", "enabled":True, "api_key":"mock-no-network"}):
            result = proposals.propose("Share material", data["start_date"], data["end_date"])
        self.assertEqual(frappe.db.count("Learning Plan", {"student": self.student.name}), 0)
        token = result["proposal_token"]
        frappe.set_user(self.outsider)
        with self.assertRaises(frappe.PermissionError): api.save_proposal(token)
        frappe.set_user(self.learner)
        saved = api.save_proposal(token)
        self.assertEqual(api.save_proposal(token)["name"], saved["name"])
        self.assertEqual(frappe.get_doc("Learning Plan", saved["name"]).created_by_type, "AI")
        frappe.cache.delete_value("ling-plan-proposal:" + token)

    def test_ai_cannot_claim_completion_or_invent_resource(self):
        self.as_student(); data = self.payload(); data["status"] = "Draft"; data["items"][0]["status"] = "Completed"
        with self.assertRaises(frappe.ValidationError): service.validate_payload(data, proposal=True)
        data = self.payload(); data["status"] = "Draft"; data["items"][0]["resources"] = ["invented"]
        with self.assertRaises(frappe.DoesNotExistError): service.validate_payload(data, proposal=True)

    def test_deletion_cleans_vector_and_dependents(self):
        vectors.upsert(self.resource, self.vector(), self.resource.metadata_hash)
        name = self.resource.name
        self.resource.delete()
        self.assertIsNone(vectors.inspect(name))
        self.assertFalse(frappe.db.exists("Learning Resource File", {"resource":name}))
        self.assertFalse(frappe.db.exists("Learning Material", {"resource":name}))

    def test_archived_vector_is_not_ranked(self):
        vectors.upsert(self.resource, self.vector(), self.resource.metadata_hash)
        self.resource.status = "Archived"; self.resource.save()
        self.assertEqual(vectors.rank(self.vector(), [self.resource.name], 10), [])

    def test_multiple_manual_plans_and_teacher_read_only(self):
        self.as_student()
        first = api.save_plan(self.payload()); second = api.save_plan(self.payload())
        self.assertNotEqual(first["name"], second["name"])
        frappe.set_user(self.teacher)
        self.assertFalse(api.get_plan(first["name"])["can_edit"])
        with self.assertRaises(frappe.PermissionError): api.save_plan(self.payload(), first["name"])

    def test_gemini_rest_contract_with_mocked_transport(self):
        from types import SimpleNamespace
        response = SimpleNamespace(raise_for_status=lambda:None, json=lambda:{"embedding":{"values":self.vector()}})
        with patch.object(embedding,"configured",return_value=True), \
             patch.object(frappe,"get_single",return_value=SimpleNamespace(get_password=lambda *args,**kwargs:"mock-no-network")), \
             patch.object(embedding.requests,"post",return_value=response) as transport:
            self.assertEqual(len(embedding.embed("Writing argumentation", "RETRIEVAL_DOCUMENT")),768)
            self.assertEqual(transport.call_args.kwargs["json"]["taskType"],"RETRIEVAL_DOCUMENT")
            self.assertEqual(transport.call_args.kwargs["json"]["outputDimensionality"],768)

    def test_specific_ai_tools_are_registered_and_no_generic_sql(self):
        from ling_ielts.ai import tools
        self.as_student()
        self.assertIn("search_learning_resources", tools.REGISTRY)
        answer = tools.execute("search_learning_resources", {"query":"Share", "semantic":False})
        self.assertTrue(answer["success"])
        self.assertFalse(tools.execute("execute_sql", {"sql":"SELECT 1"})["success"])

    def test_real_vector_index_explain_and_small_dataset_benchmark(self):
        started = time.perf_counter()
        names = []
        for i in range(100):
            name = "vector-fixture-" + str(i)
            vectors.upsert(frappe._dict(name=name, resource_type="Learning Material", status="Published"), self.vector(i % 768), "0"*64)
            names.append(name)
        rows = vectors.rank(self.vector(), names, 10)
        self.assertEqual(rows[0].distance, 0)
        plan = vectors.explain(self.vector())
        self.assertTrue(any(p.get("key") == "resource_embedding" for p in plan), str(plan))
        print("VECTOR_PROBE", frappe.as_json({"rows":100,"elapsed_seconds":round(time.perf_counter()-started,4),"explain":plan}))
