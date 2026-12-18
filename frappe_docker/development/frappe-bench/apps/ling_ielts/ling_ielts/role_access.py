"""Native document/query guards for Ling personas. These only restrict role grants."""
import frappe

MANAGER_ROLES = {"Education Manager", "System Manager"}
READ_ACTIONS = {"read", "select", "print", "report", "export", "email"}
SCOPED = {"Student", "Guardian", "Instructor", "Student Group", "Course Schedule", "Program Enrollment",
          "Student Attendance", "Assessment Plan", "Assessment Result", "Fees", "Instructor Availability",
          "IELTS Placement Test", "Level Transfer Request", "Instructor Reschedule Request"}
CATALOG = {"Program", "Course", "Room", "Academic Year", "Academic Term", "Student Batch Name",
           "Student Category", "Assessment Group", "Grading Scale", "Assessment Criteria"}
ADMIN = {"Role", "Role Profile", "User Permission", "Custom DocPerm", "DocPerm"}
TEACHER_NAV = {"Student", "Student Group", "Instructor", "Course Schedule", "Instructor Availability",
               "IELTS Placement Test", "Level Transfer Request", "Instructor Reschedule Request",
               "Student Attendance", "Student Attendance Tool", "Assessment Plan", "Assessment Result",
               "Program", "Course", "Room", "Student Leave Application"}
LEARNER_NAV = {"Student", "Student Group", "Program Enrollment", "Course Schedule", "Student Attendance",
              "Assessment Plan", "Assessment Result", "Fees", "Level Transfer Request", "Student Leave Application"}


def persona(user=None):
    user = user or frappe.session.user
    roles = set(frappe.get_roles(user))
    if user == "Administrator" or roles & MANAGER_ROLES:
        return "manager"
    if "Instructor" in roles:
        return "teacher"
    if "Student" in roles:
        return "student"
    if "Guardian" in roles:
        return "guardian"
    return "guest" if user == "Guest" else "staff"


def navigation_allowed(doctype, user=None):
    kind = persona(user)
    if doctype in ADMIN or doctype == "User":
        return kind == "manager"
    if kind == "teacher":
        return doctype in TEACHER_NAV
    if kind in ("student", "guardian"):
        return doctype in LEARNER_NAV or (kind == "guardian" and doctype == "Guardian")
    return kind != "guest"


def instructor_sql(user):
    value = frappe.db.escape(user)
    employee = (f" OR employee IN (SELECT name FROM `tabEmployee` WHERE user_id={value})"
                if frappe.db.table_exists("Employee") else "")
    return f"SELECT name FROM `tabInstructor` WHERE custom_email={value}{employee}"


def group_sql(user):
    if persona(user) == "teacher":
        return ("SELECT parent FROM `tabStudent Group Instructor` WHERE parenttype='Student Group' "
                f"AND instructor IN ({instructor_sql(user)})")
    return ("SELECT parent FROM `tabStudent Group Student` WHERE parenttype='Student Group' AND active=1 "
            f"AND student IN ({student_sql(user)})")


def student_sql(user):
    from ling_ielts.relationships import guardian_sql
    value = frappe.db.escape(user)
    kind = persona(user)
    if kind == "teacher":
        return ("SELECT student FROM `tabStudent Group Student` WHERE parenttype='Student Group' AND active=1 "
                f"AND parent IN ({group_sql(user)}) UNION SELECT parent FROM `tabStudent Guardian` "
                f"WHERE parenttype='Student' AND guardian IN (SELECT name FROM `tabGuardian` WHERE user={value})")
    if kind == "guardian":
        return ("SELECT parent FROM `tabStudent Guardian` WHERE parenttype='Student' AND guardian IN "
                f"({guardian_sql(user)})")
    return f"SELECT name FROM `tabStudent` WHERE user={value} OR student_email_id={value}"


def condition(doctype, user):
    """All identifiers come from fixed code; only escaped session identity is interpolated."""
    kind = persona(user)
    if kind == "manager":
        return ""
    if doctype == "User":
        return f"`tabUser`.name={frappe.db.escape(user)}"
    if doctype in ADMIN or kind == "guest":
        return "1=0"
    if kind == "staff":
        return ""
    table = f"`tab{doctype}`"
    if doctype == "Student":
        return f"{table}.name IN ({student_sql(user)})"
    if doctype == "Guardian":
        return f"{table}.user={frappe.db.escape(user)}" if kind == "guardian" else "1=0"
    if doctype == "Instructor":
        return f"{table}.name IN ({instructor_sql(user)})" if kind == "teacher" else "1=0"
    if doctype == "Student Group":
        return f"{table}.name IN ({group_sql(user)})"
    if doctype == "Course Schedule":
        extra = f" OR {table}.instructor IN ({instructor_sql(user)})" if kind == "teacher" else ""
        return f"({table}.student_group IN ({group_sql(user)}){extra})"
    if doctype == "Instructor Availability":
        return f"{table}.instructor IN ({instructor_sql(user)})" if kind == "teacher" else "1=0"
    if doctype == "Instructor Reschedule Request":
        return f"{table}.instructor IN ({instructor_sql(user)})" if kind == "teacher" else "1=0"
    if doctype == "IELTS Placement Test":
        if kind != "teacher":
            return "1=0"
        return (f"({table}.student IN ({student_sql(user)}) OR {table}.`giáo_viên_chấm` IN ({instructor_sql(user)}) "
                f"OR ({table}.owner={frappe.db.escape(user)} AND COALESCE({table}.student,'')=''))")
    if doctype == "Fees" and kind == "teacher":
        return "1=0"
    if doctype == "Assessment Plan":
        return (f"({table}.student_group IN ({group_sql(user)}) OR {table}.name IN "
                f"(SELECT assessment_plan FROM `tabAssessment Result` WHERE student IN ({student_sql(user)})))")
    if doctype in {"Program Enrollment", "Student Attendance", "Assessment Result", "Fees", "Level Transfer Request"}:
        return f"{table}.student IN ({student_sql(user)})"
    return ""


def query_conditions(user=None, doctype=None):
    if doctype not in SCOPED | ADMIN | {"User"}:
        return ""
    return condition(doctype, user or frappe.session.user)


def in_scope(doctype, name, user):
    if not name:
        return False
    clause = condition(doctype, user)
    if not clause:
        return True
    return bool(frappe.db.sql(f"SELECT name FROM `tab{doctype}` WHERE name=%s AND ({clause}) LIMIT 1", (name,)))


def new_scope(doc, user):
    kind = persona(user)
    if kind in ("manager", "staff"):
        return True
    if doc.doctype == "User":
        return doc.name == user
    if doc.doctype in ("Instructor Availability", "Instructor Reschedule Request"):
        owned = bool(doc.instructor and frappe.db.sql(
            f"SELECT name FROM `tabInstructor` WHERE name=%s AND name IN ({instructor_sql(user)})", (doc.instructor,)))
        return kind == "teacher" and owned and (doc.doctype != "Instructor Reschedule Request" or
            in_scope("Course Schedule", doc.course_schedule, user))
    if doc.doctype == "IELTS Placement Test":
        if not doc.is_new():
            old = frappe.get_doc(doc.doctype, doc.name)
            return (kind == "teacher" and in_scope(doc.doctype, doc.name, user)
                    and doc.student == old.student and doc.get("giáo_viên_chấm") == old.get("giáo_viên_chấm"))
        return kind == "teacher" and (not doc.student or in_scope("Student", doc.student, user))
    if doc.doctype == "Assessment Plan":
        return in_scope("Student Group", doc.student_group, user)
    if doc.doctype in ("Student Attendance", "Assessment Result"):
        if not in_scope("Student", doc.student, user):
            return False
        group = doc.student_group
        if doc.get("assessment_plan"):
            if not in_scope("Assessment Plan", doc.assessment_plan, user):
                return False
            plan_group = frappe.db.get_value("Assessment Plan", doc.assessment_plan, "student_group")
            if group and group != plan_group:
                return False
            group = plan_group
        if doc.get("course_schedule"):
            if not in_scope("Course Schedule", doc.course_schedule, user):
                return False
            schedule_group = frappe.db.get_value("Course Schedule", doc.course_schedule, "student_group")
            if group and group != schedule_group:
                return False
            group = schedule_group
        return in_scope("Student Group", group, user)
    if doc.doctype == "Level Transfer Request":
        return in_scope("Student", doc.student, user) and (kind != "teacher" or not doc.current_student_group
                or in_scope("Student Group", doc.current_student_group, user))
    return False


def has_permission(doc, user=None, ptype=None, permission_type=None, **kwargs):
    user = user or frappe.session.user
    action = ptype or permission_type or "read"
    kind = persona(user)
    if kind == "manager":
        if action not in READ_ACTIONS and doc.doctype in {"User", "Role Profile"} and user != "Administrator" and "System Manager" not in frappe.get_roles(user):
            if any(row.role in {"System Manager", "Script Manager"} for row in (doc.get("roles") or [])):
                return False
        return True
    if doc.doctype in ADMIN:
        return False
    if doc.doctype == "User":
        return doc.name == user and action in {"read", "select", "write"}
    if kind == "staff":
        return True
    if doc.doctype in CATALOG:
        return action in READ_ACTIONS
    if doc.doctype not in SCOPED:
        return True
    if kind not in {"teacher", "student", "guardian"}:
        return False
    # Desk asks permission before the new form has a class. Validate the chosen
    # class again in validate_actor_changes when the document is saved.
    if (kind == "teacher" and doc.doctype == "Level Transfer Request" and doc.is_new()
            and action in {"read", "create"} and not doc.get("student")):
        return not doc.get("current_student_group") or in_scope("Student Group", doc.current_student_group, user)
    if kind == "teacher" and doc.doctype == "Assessment Plan" and action == "create" and doc.is_new() and not doc.student_group:
        return True
    if action not in READ_ACTIONS:
        if doc.doctype == "Instructor Availability" and kind == "teacher":
            pass
        elif doc.doctype in {"IELTS Placement Test", "Assessment Plan", "Assessment Result", "Student Attendance"} and kind == "teacher":
            pass
        elif doc.doctype in {"Level Transfer Request", "Instructor Reschedule Request"}:
            if action in {"submit", "cancel", "delete", "share"} or doc.docstatus != 0:
                return False
            if not doc.is_new() and frappe.db.get_value(doc.doctype, doc.name, "status") != "Chờ duyệt":
                return False
            if doc.doctype == "Instructor Reschedule Request" and kind != "teacher":
                return False
            if doc.doctype == "Level Transfer Request" and kind == "guardian":
                return False
        else:
            return False
    return new_scope(doc, user) if doc.is_new() else in_scope(doc.doctype, doc.name, user)


def validate_actor_changes(doc, method=None):
    """Also validate submitted relations, not only the old record's saved scope."""
    user = frappe.session.user
    kind = persona(user)
    if kind == "manager":
        if doc.doctype in {"User", "Role Profile"} and user != "Administrator" and "System Manager" not in frappe.get_roles(user):
            roles = {row.role for row in (doc.get("roles") or [])}
            if doc.doctype == "Role Profile":
                from ling_ielts.setup_roles import LING_ROLE_PROFILES
                assignable = {role for values in LING_ROLE_PROFILES.values() for role in values}
                if not roles.issubset(assignable):
                    frappe.throw("Role Profile của app chỉ được chứa các vai trò nghiệp vụ Ling IELTS.", frappe.PermissionError)
            if doc.doctype == "User":
                profiles = {row.role_profile for row in (doc.get("role_profiles") or [])}
                if doc.get("role_profile_name"):
                    profiles.add(doc.role_profile_name)
                from ling_ielts.setup_roles import LING_ROLE_PROFILES
                old_profiles = set()
                if not doc.is_new():
                    old = frappe.get_doc("User", doc.name)
                    old_profiles = {row.role_profile for row in old.role_profiles}
                    if old.role_profile_name:
                        old_profiles.add(old.role_profile_name)
                if profiles != old_profiles and not profiles.issubset(LING_ROLE_PROFILES):
                    frappe.throw("Quản lý chỉ được gán các Role Profile của Ling IELTS.", frappe.PermissionError)
                for profile in profiles:
                    roles.update(row.role for row in frappe.get_doc("Role Profile", profile).roles)
            if roles & {"System Manager", "Script Manager"}:
                frappe.throw("Quản lý giáo dục không được cấp hoặc sửa quyền quản trị hệ thống.", frappe.PermissionError)
        return
    if doc.doctype == "User":
        if doc.name != user or doc.is_new():
            frappe.throw("Bạn chỉ được cập nhật hồ sơ tài khoản của mình.", frappe.PermissionError)
        old = frappe.get_doc("User", user)
        # Reject legacy security attributes as well as native v16 metadata fields.
        if doc.get("role_profile_name") != old.get("role_profile_name"):
            frappe.throw("Bạn không được tự thay đổi vai trò tài khoản.", frappe.PermissionError)
        personal = {"first_name", "middle_name", "last_name", "language", "time_zone", "user_image",
                    "phone", "mobile_no", "bio", "location", "gender", "birth_date"}
        _unchanged_except(doc, personal)
        return
    if kind not in {"teacher", "student", "guardian"}:
        return
    if not new_scope(doc, user):
        frappe.throw("Dữ liệu không thuộc lớp hoặc học viên được phép truy cập.", frappe.PermissionError)
    if doc.doctype == "IELTS Placement Test" and kind == "teacher" and doc.get("giáo_viên_chấm"):
        if not in_scope("Instructor", doc.get("giáo_viên_chấm"), user):
            frappe.throw("Bạn không được chấm bài thay giáo viên khác.", frappe.PermissionError)
    if doc.doctype == "Instructor Reschedule Request" and kind == "teacher":
        if doc.status not in (None, "", "Chờ duyệt"):
            frappe.throw("Giáo viên gửi đề nghị; quản lý mới được duyệt đổi lịch.", frappe.PermissionError)
        if not doc.is_new():
            _unchanged_except(doc, {"reason", "resolution_type", "makeup_mode", "new_schedule_date", "new_from_time", "new_to_time", "new_room"})
    if doc.doctype == "Level Transfer Request":
        if kind == "student":
            old = frappe.get_doc(doc.doctype, doc.name)
            if old.docstatus != 0 or old.status != "Chờ duyệt" or doc.status not in {"Học viên đồng ý", "Học viên từ chối"}:
                frappe.throw("Bạn chỉ được đồng ý hoặc từ chối đề xuất đang chờ.", frappe.PermissionError)
            _unchanged_except(doc, {"status", "rejection_reason"})
        elif kind == "teacher" and doc.status not in (None, "", "Chờ duyệt"):
            frappe.throw("Giáo viên không được xác nhận thay học viên hoặc hoàn tất chuyển lớp.", frappe.PermissionError)


def _unchanged_except(doc, allowed):
    if doc.is_new():
        return
    old = frappe.get_doc(doc.doctype, doc.name)
    layouts = {"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Fold"}
    for field in doc.meta.fields:
        if field.fieldtype not in layouts and field.fieldname not in allowed:
            current, previous = doc.get(field.fieldname), old.get(field.fieldname)
            if field.fieldtype in {"Table", "Table MultiSelect"}:
                # Frappe updates child timestamps on every parent save. Compare identity
                # and business fields, retaining child names to prevent reparenting.
                keys = ["name", "idx", *[f.fieldname for f in frappe.get_meta(field.options).fields if f.fieldtype not in layouts]]
                current = [{key: row.get(key) for key in keys} for row in (current or [])]
                previous = [{key: row.get(key) for key in keys} for row in (previous or [])]
            elif field.fieldtype in {"Currency", "Float", "Int", "Percent", "Check", "Duration", "Rating"}:
                from frappe.utils import flt
                current, previous = flt(current), flt(previous)
            if frappe.as_json(current) != frappe.as_json(previous):
                frappe.throw("Bạn không được thay đổi trường {0}.".format(field.label), frappe.PermissionError)


@frappe.whitelist()
def attendance_records(based_on, date=None, student_group=None, course_schedule=None):
    """Wrap the native tool, whose internal child-table reads bypass list permissions."""
    frappe.has_permission("Student Attendance Tool", "read", throw=True)
    if course_schedule:
        schedule = frappe.get_doc("Course Schedule", course_schedule)
        schedule.check_permission("read")
        if student_group and student_group != schedule.student_group:
            frappe.throw("Lớp không khớp buổi học.", frappe.PermissionError)
        student_group = schedule.student_group
    group = frappe.get_doc("Student Group", student_group)
    group.check_permission("read")
    from education.education.doctype.student_attendance_tool.student_attendance_tool import get_student_attendance_records
    return get_student_attendance_records(based_on, date, student_group, course_schedule)
