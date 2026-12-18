"""Upload policy only: inspect signatures/container names, never extract learning content."""
import io
import zipfile
from pathlib import PurePath

import frappe
from frappe import _
from frappe.core.api.file import get_max_file_size

MIME = {
    "pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "mp3": "audio/mpeg", "wav": "audio/wav", "mp4": "video/mp4", "png": "image/png",
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
}

# Tài liệu học tập chỉ nhận file qua Learning Resource File (để áp role + quyền tải riêng).
DIRECT_ATTACH_BLOCKED = ("Learning Resource", "Learning Material", "Assessment Resource")


def reject_direct_attachment(doctype):
    if doctype in DIRECT_ATTACH_BLOCKED:
        frappe.throw(_("Hãy thêm file qua Learning Resource File để áp dụng vai trò và quyền tải riêng."),
            frappe.PermissionError)


def policy():
    settings = frappe.get_single("Learning Resource Settings")
    if not settings.max_file_size_mb or not settings.max_attachments:
        frappe.throw(_("Please configure Learning Resource Settings before uploading."))
    return settings


def lines(value):
    return {line.strip().lower() for line in (value or "").splitlines() if line.strip()}


def validate_upload(name, content):
    settings = policy()
    if not isinstance(name, str) or not name or any(c in name for c in ("/", "\\", "\x00", "\r", "\n")):
        frappe.throw(_("Tên file không hợp lệ."))
    ext = PurePath(name).suffix.lower().lstrip(".")
    if ext not in MIME or ext not in lines(settings.allowed_extensions):
        frappe.throw(_("Định dạng file chưa được cho phép."))
    if MIME[ext] not in lines(settings.allowed_mime_types):
        frappe.throw(_("MIME của file chưa được cho phép."))
    if not isinstance(content, bytes) or not content:
        frappe.throw(_("File rỗng hoặc nội dung không hợp lệ."))
    if len(content) > min(settings.max_file_size_mb * 1024 * 1024, get_max_file_size()):
        frappe.throw(_("File vượt quá dung lượng được cấu hình."))
    signatures = {
        "pdf": content.startswith(b"%PDF-"), "png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": content.startswith(b"\xff\xd8\xff"), "jpeg": content.startswith(b"\xff\xd8\xff"),
        "webp": content.startswith(b"RIFF") and content[8:12] == b"WEBP",
        "wav": content.startswith(b"RIFF") and content[8:12] == b"WAVE",
        "mp4": content[4:8] == b"ftyp", "mp3": content.startswith(b"ID3") or (
            len(content) >= 2 and content[0] == 255 and content[1] & 0xE0 == 0xE0),
    }
    if ext in ("docx", "xlsx"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = {x.filename.lower() for x in archive.infolist()}
                required = "word/document.xml" if ext == "docx" else "xl/workbook.xml"
                valid = "[content_types].xml" in names and required in names
                valid = valid and not any("vbaproject" in n or n.endswith((".exe", ".dll", ".js", ".vbs")) for n in names)
        except (zipfile.BadZipFile, ValueError):
            valid = False
    else:
        valid = signatures.get(ext, False)
    if not valid:
        frappe.throw(_("Nội dung file không khớp định dạng hoặc có thành phần bị cấm."))
    return MIME[ext]
