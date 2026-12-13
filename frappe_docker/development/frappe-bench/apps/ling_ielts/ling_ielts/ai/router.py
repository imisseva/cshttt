"""Local intent hints narrow the role-filtered tool list without an extra LLM call."""
import re
import unicodedata


def select(message, allowed):
    text = unicodedata.normalize("NFD", message.lower().replace("đ", "d"))
    text = " ".join("".join(c for c in text if not unicodedata.combining(c)).split())

    def hit(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", text))

    chosen = set()
    center = hit("trung tam|toan truong|toan he thong|center")
    many = hit("cac lop|moi lop|tung lop|nhieu lop|tat ca lop|toan bo lop|lop toi (day|dang day|phu trach)|my classes|all classes")
    grades = hit("diem(?! danh)|ket qua|hoc luc|thanh tich|scores?|grades?|band|kiem tra|danh gia")
    attendance = hit("diem danh|chuyen can|vang|di hoc|co mat|attendance")
    support = hit("ho tro|can chu y|duoi|thap hon|kem|yeu|nguy co|at risk")
    specific = hit("lop|class|nhom")
    if hit("hoc phi|cong no|no phi|thanh toan|tai chinh|doanh thu|phi phai thu|fees?|payment"):
        chosen.update(["get_center_financial_summary", "get_student_fee_summary"])
    if hit("lich|thoi khoa bieu|buoi day|buoi hoc|schedule|day bu|day thay"):
        chosen.update(["get_my_learning_schedule", "get_instructor_schedule", "get_reschedule_request_status"])
    if hit("xin nghi|don nghi|nghi hoc|leave"):
        chosen.update(["get_leave_request_status", "get_reschedule_request_status"])
    if hit("tai lieu|bai tap|file|hoc lieu|resources?|document"):
        chosen.update(["search_learning_resources", "get_learning_resource"])
    if hit("ke hoach|lo trinh|plan|muc tieu"):
        chosen.update(["propose_personal_learning_plan", "get_student_learning_progress"])
    if hit("tien bo|qua trinh hoc|tien do|cai thien|progress|tinh hinh hoc"):
        chosen.add("get_student_learning_progress")
    if hit("dau vao|placement|xep lop"):
        chosen.add("get_placement_test_results")
    if hit("cap do|chuyen lop|chuyen cap|level|ghi danh"):
        chosen.add("get_level_history")
    if hit("ho so|thong tin hoc vien|profile"):
        chosen.add("get_student_profile")
    if hit("si so|bao nhieu|so luong|tong so|danh sach lop|lop nao|may lop|may hoc vien|how many") and not (grades or attendance):
        chosen.update(["list_class_sizes", "get_center_student_count", "get_center_overview"])
    if hit("tong quan|thong ke dao tao|chat luong dao tao|overview"):
        chosen.update(["get_center_overview", "get_center_learning_statistics", "list_class_sizes"])
    if center and (grades or attendance or hit("hoc tap|dao tao")):
        chosen.add("get_center_learning_statistics")
        many = True
    if (grades or attendance) and not (center and "get_center_learning_statistics" in allowed and not support):
        if many and not support:
            if grades:
                chosen.add("get_my_classes_score_summary")
            if attendance:
                chosen.add("get_my_classes_attendance_summary")
        else:
            chosen.add("list_class_sizes")
            if grades:
                chosen.update(["get_class_scores", "get_assessment_results", "get_student_learning_progress"])
            if attendance:
                chosen.update(["get_class_attendance", "get_student_attendance_summary"])
            if not specific:
                if grades:
                    chosen.add("get_my_classes_score_summary")
                if attendance:
                    chosen.add("get_my_classes_attendance_summary")
    if support:
        chosen.update(["get_students_needing_support", "list_class_sizes"])
    if specific and not chosen:
        chosen.update(["list_class_sizes", "get_class_overview", "get_class_scores", "get_class_attendance"])
    selected = chosen.intersection(allowed)
    # Unclear follow-ups keep existing permitted capabilities; omit unrelated new reports.
    if not selected:
        from ling_ielts.ai.aggregates import ROLES
        selected = set(allowed) - set(ROLES)
    return selected
