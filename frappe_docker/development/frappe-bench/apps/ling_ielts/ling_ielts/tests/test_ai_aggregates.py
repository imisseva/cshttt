from unittest import TestCase

from ling_ielts.ai import router, tools


class AggregateRoutingTests(TestCase):
    def test_multi_class_question_routes_directly(self):
        questions = {
            "thống kê điểm số của các lớp tôi đang dạy hiện tại": "get_my_classes_score_summary",
            "Chuyên cần của từng lớp": "get_my_classes_attendance_summary",
            "diem danh cac lop": "get_my_classes_attendance_summary",
            "Tổng hợp điểm và chuyên cần toàn trung tâm": "get_center_learning_statistics",
        }
        for question, expected in questions.items():
            self.assertEqual(router.select(question, tools.REGISTRY), {expected})

    def test_mixed_question_and_learner_scope(self):
        self.assertEqual(router.select("điểm số và điểm danh các lớp", tools.REGISTRY),
                         {"get_my_classes_attendance_summary", "get_my_classes_score_summary"})
        allowed = {"get_student_fee_summary", "get_my_learning_schedule"}
        self.assertEqual(router.select("tổng học phí", allowed), {"get_student_fee_summary"})
        self.assertEqual(router.select("còn tháng trước thì sao", allowed), allowed)

    def test_support_requires_a_threshold(self):
        import jsonschema
        schema = tools.REGISTRY["get_students_needing_support"]["schema"]
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate({"student_group": "A"}, schema)
        jsonschema.validate({"student_group": "A", "min_attendance": 80}, schema)
