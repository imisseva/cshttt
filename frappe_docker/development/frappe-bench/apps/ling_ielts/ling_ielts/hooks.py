app_name = "ling_ielts"
app_title = "Ling Ielts"
app_publisher = "Ling IELTS"
app_description = "Custom app for Ling IELTS on ERPNext Education"
app_email = "admin@lingielts.local"
app_license = "mit"

# Apps
# ------------------

required_apps = ["frappe", "erpnext", "education"]

# Each item in the list will be shown as an app in the apps page
add_to_apps_screen = [
	{
		"name": "ling_ielts",
		"logo": "/assets/ling_ielts/ling-logo.svg",
		"title": "Ling IELTS",
		"route": "/desk/ling-ielts/ling-overview",
		"has_permission": "ling_ielts.api.permission.has_app_permission",
	}
]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `ling_ielts/dock/ling_ielts/ling_ielts.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = ["ling_ui.bundle.css"]
app_include_js = ["ling_ui.bundle.js"]

# include js, css files in header of web template
web_include_css = [
    "/assets/ling_ielts/css/design_tokens.css?v=20261213-sky1",
    "/assets/ling_ielts/css/shared_components.css?v=20261213-sky1",
]
# web_include_js = "/assets/ling_ielts/js/ling_ielts.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "ling_ielts/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
    "Learning Resource": "public/js/resource_sharing.js",
    "Learning Resource File": "public/js/resource_sharing.js",
	"Instructor": "public/js/instructor.js",
	"Student Attendance Tool": "public/js/attendance_tool.js",
	"Fees": "public/js/fees.js",
	"Fee Structure": "public/js/fee_structure.js",
	"Program Enrollment": "public/js/program_enrollment.js",
	"Student": "public/js/student.js",
	"Course Schedule": "public/js/course_schedule.js",
	"Student Group": "public/js/student_group.js",
	"Assessment Plan": "public/js/assessment_plan.js",
	"Assessment Result": "public/js/assessment_result.js",
}
doctype_list_js = {"Assessment Plan": "public/js/assessment_plan_list.js"}
doctype_calendar_js = {"Assessment Plan": "public/js/assessment_plan_calendar.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "ling_ielts/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
role_home_page = {
	"Student": "ling-portal",
	"Guardian": "ling-portal",
}

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "ling_ielts.utils.jinja_methods",
# 	"filters": "ling_ielts.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "ling_ielts.install.before_install"
# after_install = "ling_ielts.install.after_install"
after_migrate = [
    "ling_ielts.setup_roles.ensure_ling_roles_and_profiles",
    "ling_ielts.localization.enable_vietnamese_once",
    "ling_ielts.localization.ensure_ui_fixes",
    "ling_ielts.ling_assessment.fill_missing_plan_titles",
]
boot_session = "ling_ielts.role_ui.boot_session"

# Uninstallation
# ------------

# before_uninstall = "ling_ielts.uninstall.before_uninstall"
# after_uninstall = "ling_ielts.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "ling_ielts.utils.before_app_install"
# after_app_install = "ling_ielts.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "ling_ielts.utils.before_app_uninstall"
# after_app_uninstall = "ling_ielts.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "ling_ielts.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "ling_ielts.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "ling_ielts.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["ling_ielts.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

override_doctype_class = {
    "Student Leave Application": "ling_ielts.student_leave.LingStudentLeaveApplication",
    "Assessment Plan": "ling_ielts.ling_assessment.LingAssessmentPlan",
    "Assessment Result": "ling_ielts.ling_assessment.LingAssessmentResult",
}

has_permission = {
    "Student Leave Application": "ling_ielts.leave_permissions.has_permission"
}
permission_query_conditions = {
    "Student Leave Application": "ling_ielts.leave_permissions.query_conditions"
}

doc_events = {
    "DocShare": {
        "validate": ["ling_ielts.resources.model.validate_share", "ling_ielts.resources.file_security.validate_file_share"],
        "on_trash": "ling_ielts.resources.sharing.on_share_removed",
    },
    "Student": {"before_validate": "ling_ielts.student_guardian.validate_guardian_by_age"},
    "Program Enrollment": {
        "before_validate": "ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test.autofill_program_enrollment_from_placement",
    },
    "Student Attendance": {"validate": "ling_ielts.student_leave.guard_attendance"},
	"Course Schedule": {
		"validate": [
			"ling_ielts.ling_scheduling.validate_course_schedule",
			"ling_ielts.ling_room.validate_course_schedule_room",
		],
		"on_update": [
			"ling_ielts.ling_online.on_course_schedule_update",
			"ling_ielts.student_leave.on_course_schedule_rescheduled",
		],
		"on_trash": "ling_ielts.ling_online.on_course_schedule_trash",
	},
	"Payment Entry": {"before_cancel": "ling_ielts.ling_fees.guard_payment_cancellation"},
	"Fees": {
		"validate": "ling_ielts.ling_fees.validate_fees_discount",
		"on_submit": "ling_ielts.vnpay.notify_fee_submitted",
	},
	"Student Group": {
		"validate": [
			"ling_ielts.ling_fees.validate_student_group_fees",
			"ling_ielts.ling_class.validate_weekly_schedule",
			"ling_ielts.ling_room.validate_student_group_room_capacity",
		]
	},
	"Student Leave Application": {
		"before_insert": "ling_ielts.ling_leave.before_insert_student_leave",
		"before_validate": ["ling_ielts.leave_permissions.validate_access", "ling_ielts.ling_leave.validate_student_leave"],
		"before_submit": "ling_ielts.ling_leave.before_submit_student_leave",
	},
	"Assessment Plan": {
		"before_validate": ["ling_ielts.localization.ensure_assessment_grading_scale"],
		"on_submit": "ling_ielts.ling_scheduling.notify_assessment_plan_created",
	},
	"Assessment Result": {
		"before_validate": ["ling_ielts.localization.ensure_assessment_grading_scale"],
		"on_submit": "ling_ielts.ling_assessment.notify_assessment_result_submitted",
	},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
    "cron": {
        "*/5 * * * *": ["ling_ielts.tasks.notify_overdue_leave_requests"],
        "* * * * *": [
            "ling_ielts.ai.agent.expire_turns",
            "ling_ielts.ai.reports.expire_stale_reports",
            "ling_ielts.ai.monthly.check_schedule",
        ],
    }
}

# Monthly delivery owns its optional email; native Notification Log must not email twice.
notification_skip_email_types = ["Ling Monthly Learning"]

has_permission.update({
    "Ling AI Chat Session": "ling_ielts.ai.security.has_permission",
    "Ling AI Chat Message": "ling_ielts.ai.security.has_permission",
    "Ling AI Progress Report": "ling_ielts.ai.security.has_permission",
})
permission_query_conditions.update({
    "Ling AI Chat Session": "ling_ielts.ai.security.query_conditions",
    "Ling AI Chat Message": "ling_ielts.ai.security.message_query_conditions",
    "Ling AI Progress Report": "ling_ielts.ai.security.report_query_conditions",
})

# Resource model: Phase 1 is staff-only. Native Share remains the grant mechanism;
# learner and file policies are introduced in their separately approved phases.
for _resource_dt in ("Learning Resource", "Learning Material", "Assessment Resource"):
    has_permission[_resource_dt] = "ling_ielts.resources.model.has_permission"
    permission_query_conditions[_resource_dt] = "ling_ielts.resources.model.query_conditions"

# Add restrictive hooks alongside native controllers; native hooks still run.
for _dt in (
    "User", "Role", "Role Profile", "User Permission", "Custom DocPerm", "DocPerm",
    "Student", "Guardian", "Instructor", "Student Group", "Course Schedule", "Program Enrollment",
    "Student Attendance", "Assessment Plan", "Assessment Result", "Fees", "Instructor Availability",
    "IELTS Placement Test", "Level Transfer Request", "Instructor Reschedule Request",
):
    has_permission[_dt] = "ling_ielts.role_access.has_permission"
    permission_query_conditions[_dt] = "ling_ielts.role_access.query_conditions"

for _dt in ("Program", "Course", "Room"):
    has_permission[_dt] = "ling_ielts.role_access.has_permission"

for _dt in ("User", "Role Profile", "Instructor Availability", "IELTS Placement Test", "Level Transfer Request",
            "Instructor Reschedule Request", "Assessment Plan", "Assessment Result", "Student Attendance"):
    doc_events.setdefault(_dt, {}).setdefault("before_validate", [])
    doc_events[_dt]["before_validate"].append("ling_ielts.role_access.validate_actor_changes")

override_whitelisted_methods = {
    "frappe.share.add": "ling_ielts.resources.sharing.share_add",
    "frappe.share.set_permission": "ling_ielts.resources.sharing.share_set_permission",
    "upload_file": "ling_ielts.api.resources.upload_file",
    "frappe.handler.upload_file": "ling_ielts.api.resources.upload_file",
    "frappe.core.api.file.zip_files": "ling_ielts.resources.file_security.zip_files",
    "frappe.core.doctype.file.file.zip_files": "ling_ielts.resources.file_security.zip_files",
    "education.education.doctype.student_attendance_tool.student_attendance_tool.get_student_attendance_records":
        "ling_ielts.role_access.attendance_records",
}

extend_doctype_class = {"File": ["ling_ielts.resources.file_security.ResourceFileMixin"]}
has_permission["File"] = "ling_ielts.resources.file_security.file_permission"
has_permission["Learning Resource File"] = "ling_ielts.resources.file_model.has_permission"
permission_query_conditions["Learning Resource File"] = "ling_ielts.resources.file_model.query_conditions"

for _account_dt in ("Student", "Guardian", "User"):
    doc_events.setdefault(_account_dt, {}).setdefault("on_update", [])
    doc_events[_account_dt]["on_update"].append("ling_ielts.resources.sharing.reconcile_accounts")
    doc_events[_account_dt]["after_delete"] = "ling_ielts.resources.sharing.reconcile_accounts"

doc_events["Learning Resource"] = {
    "before_validate": "ling_ielts.resources.embedding.before_validate",
    "on_update": "ling_ielts.resources.embedding.on_update",
    "on_trash": "ling_ielts.resources.embedding.on_trash",
}
for _metadata_dt in ("Learning Material", "Assessment Resource", "Learning Skill", "Learning Material Type", "Assessment Type", "Program"):
    doc_events.setdefault(_metadata_dt, {}).setdefault("on_update", [])
    doc_events[_metadata_dt]["on_update"].append("ling_ielts.resources.embedding.refresh_metadata")
    doc_events[_metadata_dt]["after_rename"] = "ling_ielts.resources.embedding.refresh_metadata"
for _plan_dt in ("Learning Plan", "Learning Plan Item"):
    has_permission[_plan_dt] = "ling_ielts.learning_plans.service.has_permission"
    permission_query_conditions[_plan_dt] = "ling_ielts.learning_plans.service.query_conditions"
doc_events["DocShare"]["validate"].append("ling_ielts.learning_plans.service.reject_share")

# scheduler_events = {
# 	"all": [
# 		"ling_ielts.tasks.all"
# 	],
# 	"daily": [
# 		"ling_ielts.tasks.daily"
# 	],
# 	"hourly": [
# 		"ling_ielts.tasks.hourly"
# 	],
# 	"weekly": [
# 		"ling_ielts.tasks.weekly"
# 	],
# 	"monthly": [
# 		"ling_ielts.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "ling_ielts.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "ling_ielts.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "ling_ielts.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "ling_ielts.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
before_request = ["ling_ielts.role_ui.route_login"]
# after_request = ["ling_ielts.utils.after_request"]

# Job Events
# ----------
# before_job = ["ling_ielts.utils.before_job"]
# after_job = ["ling_ielts.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"ling_ielts.auth.validate"
# ]

# on_social_login = "ling_ielts.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

