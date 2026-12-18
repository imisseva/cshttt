"""VNPay Sandbox integration for Ling IELTS student/guardian tuition payments."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import time
from urllib.parse import quote_plus

import frappe
from frappe import _
from frappe.utils import flt, get_url, nowdate
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

from ling_ielts.api.portal import _check_student_access, _require_logged_in
from ling_ielts.ling_online import _create_in_app_notifications

DEFAULT_VNPAY_URL = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
VN_TZ = timezone(timedelta(hours=7))


def _get_vnpay_config() -> dict:
    conf = frappe.conf or {}
    tmn_code = (conf.get("vnpay_tmn_code") or "").strip()
    hash_secret = (conf.get("vnpay_hash_secret") or "").strip()
    if not tmn_code or not hash_secret:
        frappe.throw(
            _(
                "Chưa cấu hình VNPay Sandbox (vnpay_tmn_code, vnpay_hash_secret) trong site_config.json."
            )
        )
    return {
        "tmn_code": tmn_code,
        "hash_secret": hash_secret,
        "payment_url": (conf.get("vnpay_url") or DEFAULT_VNPAY_URL).strip(),
        "return_url": (conf.get("vnpay_return_url") or "").strip(),
        "bank_code": (
            conf.get("vnpay_bank_code")
            if "vnpay_bank_code" in conf
            else "NCB"
        ),
    }


def _build_query_string(params: dict) -> str:
    items = sorted(
        (str(k), str(v))
        for k, v in params.items()
        if v is not None and str(v) != ""
    )
    return "&".join(f"{quote_plus(k)}={quote_plus(v)}" for k, v in items)


def _sign_vnpay(params: dict, secret: str) -> str:
    clean = {
        k: v
        for k, v in params.items()
        if k not in ("vnp_SecureHash", "vnp_SecureHashType")
    }
    raw = _build_query_string(clean)
    return hmac.new(
        secret.encode("utf-8"), raw.encode("utf-8"), hashlib.sha512
    ).hexdigest()


def _verify_vnpay_signature(params: dict, secret: str) -> bool:
    received = str(params.get("vnp_SecureHash") or "").strip()
    if not received:
        return False
    expected = _sign_vnpay(params, secret)
    return hmac.compare_digest(expected.lower(), received.lower())


def _resolve_base_url() -> str:
    req = getattr(frappe, "request", None)
    host_url = getattr(req, "host_url", None) if req else None
    if host_url:
        return host_url.rstrip("/")
    return get_url().rstrip("/")


def _render_qr_svg(url: str) -> str:
    import io
    import re
    import pyqrcode

    buf = io.BytesIO()
    pyqrcode.create(url).svg(buf, scale=3, quiet_zone=2)
    svg = buf.getvalue().decode("utf-8")
    m = re.search(r'height="(\d+)"\s+width="(\d+)"', svg)
    if m and "viewBox=" not in svg:
        h, w = m.group(1), m.group(2)
        svg = svg.replace(
            m.group(0),
            f'viewBox="0 0 {w} {h}" width="220" height="220"',
            1,
        )
    return svg


def _portal_redirect(status: str, fee_name: str = "", code: str = "") -> None:
    query = f"tab=fees&vnpay={quote_plus(status)}"
    if fee_name:
        query += f"&fee={quote_plus(fee_name)}"
    if code:
        query += f"&code={quote_plus(code)}"
    frappe.local.response["type"] = "redirect"
    frappe.local.response["location"] = f"/ling-portal?{query}"


@frappe.whitelist()
def create_payment_url(fee_name: str) -> dict:
    """Create a VNPay Sandbox payment URL and QR SVG for an unpaid submitted Fee."""
    user = _require_logged_in()
    if not fee_name:
        frappe.throw(_("Thiếu mã phiếu học phí."))

    fee = frappe.get_doc("Fees", fee_name)
    _check_student_access(fee.student, user)

    if fee.docstatus != 1 or flt(fee.outstanding_amount) <= 0:
        frappe.throw(_("Phiếu học phí này không ở trạng thái chờ thanh toán."))

    cfg = _get_vnpay_config()
    amount_vnd = int(round(flt(fee.outstanding_amount)))
    if amount_vnd <= 0:
        frappe.throw(_("Số tiền thanh toán không hợp lệ."))

    txn_ref = f"{fee.name}-{int(time.time())}"
    return_url = cfg["return_url"] or (
        f"{_resolve_base_url()}/api/method/ling_ielts.vnpay.vnpay_return"
    )
    ip_addr = getattr(frappe.local, "request_ip", None) or "127.0.0.1"
    create_date = datetime.now(VN_TZ).strftime("%Y%m%d%H%M%S")

    params = {
        "vnp_Version": "2.1.0",
        "vnp_Command": "pay",
        "vnp_TmnCode": cfg["tmn_code"],
        "vnp_Amount": str(amount_vnd * 100),
        "vnp_CurrCode": "VND",
        "vnp_TxnRef": txn_ref,
        "vnp_OrderInfo": f"Thanh toan hoc phi {fee.name}",
        "vnp_OrderType": "other",
        "vnp_Locale": "vn",
        "vnp_ReturnUrl": return_url,
        "vnp_IpAddr": ip_addr,
        "vnp_CreateDate": create_date,
    }
    if cfg.get("bank_code"):
        params["vnp_BankCode"] = str(cfg["bank_code"]).strip()
    params["vnp_SecureHash"] = _sign_vnpay(params, cfg["hash_secret"])
    payment_url = f"{cfg['payment_url']}?{_build_query_string(params)}"

    frappe.cache().set_value(
        f"vnpay_txn:{txn_ref}",
        {"fee": fee.name, "amount": amount_vnd, "user": user},
        expires_in_sec=3600,
    )

    return {
        "fee_name": fee.name,
        "txn_ref": txn_ref,
        "amount": amount_vnd,
        "payment_url": payment_url,
        "qr_svg": _render_qr_svg(payment_url),
    }


def _record_vnpay_payment(
    fee_name: str, txn_no: str, txn_ref: str, vnp_amount_x100: str, commit: bool = True
) -> bool:
    """Create and submit a Payment Entry for a verified VNPay transaction.

    Returns True if newly recorded or already recorded idempotently.
    """
    amount = str(vnp_amount_x100)
    if not (txn_no or txn_ref) or not amount.isascii() or not amount.isdigit() or len(amount) > 18:
        return False
    paid = int(amount)
    if paid <= 0 or paid % 100:
        return False
    reference = txn_no or txn_ref
    prev_user = frappe.session.user
    frappe.set_user("Administrator")
    try:
        try:
            fee = frappe.get_doc("Fees", fee_name, for_update=True)
        except frappe.DoesNotExistError:
            return False
        if fee.docstatus != 1:
            return False

        # Serialize callbacks for this fee. A transaction number alone does not
        # prove that a receipt was allocated to this invoice.
        receipts = frappe.db.sql("""
            SELECT p.payment_type, r.reference_name, r.allocated_amount
            FROM `tabPayment Entry` p
            LEFT JOIN `tabPayment Entry Reference` r
              ON r.parent = p.name AND r.reference_doctype = 'Fees'
            WHERE p.docstatus = 1 AND p.reference_no = %s
            FOR UPDATE
        """, (reference,), as_dict=True)
        paid_vnd = paid // 100
        if receipts:
            return flt(fee.outstanding_amount) == 0 and any(
                row.payment_type == "Receive" and row.reference_name == fee.name
                and flt(row.allocated_amount) == paid_vnd for row in receipts
            )
        if paid_vnd != flt(fee.outstanding_amount):
            frappe.log_error(
                f"VNPay amount mismatch for {fee.name}: got {paid_vnd}, expected {fee.outstanding_amount}",
                "VNPay Payment Mismatch",
            )
            return False

        bank_account = frappe.db.get_value(
            "Company", fee.company, "default_bank_account"
        ) or frappe.db.get_value("Company", fee.company, "default_cash_account")
        if not bank_account:
            frappe.log_error(
                f"Missing default_bank_account/default_cash_account for company {fee.company}",
                "VNPay Payment Error",
            )
            return False

        pe = get_payment_entry(
            "Fees",
            fee.name,
            party_type="Student",
            payment_type="Receive",
            party_amount=fee.outstanding_amount,
            bank_account=bank_account,
        )
        pe.reference_no = reference
        pe.reference_date = nowdate()
        pe.remarks = f"Thanh toán học phí qua VNPay (TxnRef: {txn_ref}, TxnNo: {txn_no})"
        pe.insert(ignore_permissions=True)
        pe.submit()
        if commit:
            frappe.db.commit()

        _notify_managers_fee_paid(fee, pe.name)
        if commit:
            frappe.db.commit()
        return True
    finally:
        frappe.set_user(prev_user)


@frappe.whitelist(allow_guest=True)
def vnpay_return(**kwargs):
    """Handle VNPay browser redirect callback, verify HMAC-SHA512, and settle Fee."""
    raw_params = dict(frappe.form_dict or {})
    raw_params.update(kwargs)
    vnp_params = {
        str(k): str(v) for k, v in raw_params.items() if str(k).startswith("vnp_")
    }

    txn_ref = vnp_params.get("vnp_TxnRef", "")
    cached = frappe.cache().get_value(f"vnpay_txn:{txn_ref}") if txn_ref else None
    fee_name = (
        cached.get("fee")
        if isinstance(cached, dict) and cached.get("fee")
        else (txn_ref.rsplit("-", 1)[0] if "-" in txn_ref else "")
    )

    try:
        cfg = _get_vnpay_config()
    except Exception:
        _portal_redirect("invalid", fee_name)
        return

    if not _verify_vnpay_signature(vnp_params, cfg["hash_secret"]):
        _portal_redirect("invalid", fee_name)
        return

    resp_code = vnp_params.get("vnp_ResponseCode", "")
    txn_status = vnp_params.get("vnp_TransactionStatus", resp_code)
    if resp_code == "00" and txn_status == "00" and fee_name:
        ok = _record_vnpay_payment(
            fee_name=fee_name,
            txn_no=vnp_params.get("vnp_TransactionNo", ""),
            txn_ref=txn_ref,
            vnp_amount_x100=vnp_params.get("vnp_Amount", "0"),
        )
        _portal_redirect("success" if ok else "review", fee_name)
        return

    _portal_redirect("failed", fee_name, resp_code)


def _get_fee_recipient_emails(student_id: str) -> list[str]:
    emails: set[str] = set()
    stu = frappe.db.get_value(
        "Student", student_id, ["user", "student_email_id"], as_dict=True
    )
    if stu:
        for val in (stu.get("user"), stu.get("student_email_id")):
            if val:
                emails.add(val.strip().lower())

    guardian_ids = frappe.get_all(
        "Student Guardian",
        filters={"parent": student_id, "parenttype": "Student"},
        pluck="guardian",
    )
    if guardian_ids:
        guardians = frappe.get_all(
            "Guardian",
            filters={"name": ["in", guardian_ids]},
            fields=["user", "email_address"],
        )
        for g in guardians:
            for val in (g.get("user"), g.get("email_address")):
                if val:
                    emails.add(val.strip().lower())
    return sorted(emails)


def notify_fee_submitted(doc, method=None):
    """Send in-app notification to student & guardians when a Fee is submitted."""
    if not getattr(doc, "student", None) or flt(getattr(doc, "outstanding_amount", 0)) <= 0:
        return
    recipients = _get_fee_recipient_emails(doc.student)
    if not recipients:
        return

    amount_str = frappe.format_value(doc.outstanding_amount, {"fieldtype": "Currency"})
    student_name = getattr(doc, "student_name", None) or doc.student
    program = getattr(doc, "program", None) or ""
    subject = f"Thông báo học phí mới: {doc.name} ({amount_str})"
    desc = f"Học viên {student_name}" + (f" · Cấp độ: {program}" if program else "")
    desc += f" · Cần thanh toán: {amount_str}. Mở mục Học phí trên Portal để quét QR VNPay."
    _create_in_app_notifications(recipients, subject, desc, "Fees", doc.name)


def _notify_managers_fee_paid(fee, payment_entry_name: str) -> None:
    manager_users = frappe.get_all(
        "Has Role",
        filters={
            "role": ["in", ["Education Manager", "Accounts Manager"]],
            "parenttype": "User",
        },
        pluck="parent",
    )
    if not manager_users:
        return
    amount_str = frappe.format_value(fee.outstanding_amount, {"fieldtype": "Currency"})
    student_name = getattr(fee, "student_name", None) or fee.student
    subject = f"Đã thu học phí qua VNPay: {fee.name}"
    desc = (
        f"Học viên {student_name} đã thanh toán {amount_str} qua VNPay. "
        f"Phiếu thu tự động: {payment_entry_name}."
    )
    _create_in_app_notifications(manager_users, subject, desc, "Fees", fee.name)
