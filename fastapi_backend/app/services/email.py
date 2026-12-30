"""Email delivery: SMTP in production, local JSON outbox in development/tests.

If no email transport is configured in production, sending fails loudly with
EmailNotConfigured so the API can show a clear setup error instead of
pretending that an email was sent.
"""

from __future__ import annotations

import json
import re
import smtplib
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from app.core.config import settings

_LINK_RE = re.compile(r'href="(https?://[^"]+)"')


class EmailNotConfigured(Exception):
    pass


class EmailDeliveryError(Exception):
    pass


def email_transport() -> str:
    """Return 'smtp' | 'outbox' | 'unconfigured'."""
    mode = (settings.EMAIL_TRANSPORT or "auto").strip().lower()
    if mode == "disabled":
        return "unconfigured"
    if mode == "outbox":
        return "unconfigured" if settings.is_production else "outbox"
    if mode == "smtp":
        return "smtp" if settings.SMTP_HOST else "unconfigured"
    # auto
    if settings.SMTP_HOST:
        return "smtp"
    if settings.is_dev:
        return "outbox"
    return "unconfigured"


def email_is_configured() -> bool:
    return email_transport() in ("smtp", "outbox")


def _outbox_dir() -> Path:
    path = Path(settings.OUTBOX_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _extract_links(html: str) -> list[str]:
    seen: list[str] = []
    for link in _LINK_RE.findall(html or ""):
        if link not in seen:
            seen.append(link)
    return seen


def send_email(to: str, subject: str, html: str, text: str | None = None) -> dict:
    """Send an email. Returns {'transport': 'smtp'|'outbox', ...} or raises."""
    transport = email_transport()
    if transport == "unconfigured":
        raise EmailNotConfigured(
            "Email service is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, "
            "SMTP_PASSWORD and SMTP_FROM in the backend environment."
        )

    if transport == "outbox":
        now = datetime.now(timezone.utc)
        record = {
            "id": uuid.uuid4().hex,
            "to": to,
            "from": settings.SMTP_FROM or f"{settings.EMAIL_FROM_NAME} <no-reply@localhost>",
            "subject": subject,
            "html": html,
            "text": text or "",
            "links": _extract_links(html),
            "created_at": now.isoformat(),
        }
        filename = f"{now.strftime('%Y%m%d-%H%M%S')}-{record['id'][:8]}.json"
        target = _outbox_dir() / filename
        target.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"transport": "outbox", "file": str(target), "links": record["links"]}

    # SMTP
    sender = settings.SMTP_FROM or settings.SMTP_USERNAME or "no-reply@localhost"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{settings.EMAIL_FROM_NAME} <{sender}>" if "<" not in str(sender) else str(sender)
    msg["To"] = to
    msg.set_content(text or re.sub(r"<[^>]+>", " ", html or ""))
    msg.add_alternative(html or "", subtype="html")
    try:
        if settings.SMTP_USE_SSL:
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
                if settings.SMTP_USERNAME:
                    server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
                server.ehlo()
                if settings.SMTP_USE_TLS:
                    server.starttls()
                    server.ehlo()
                if settings.SMTP_USERNAME:
                    server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
                server.send_message(msg)
    except Exception as exc:  # pragma: no cover - network error path
        raise EmailDeliveryError("Could not send email through the configured SMTP server.") from exc
    return {"transport": "smtp"}


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
def _wrap(platform_name: str, title: str, body_html: str) -> str:
    return f"""<!doctype html>
<html><body style="margin:0;background:#f5f7fb;font-family:Segoe UI,Arial,sans-serif;color:#111c35;">
  <div style="max-width:560px;margin:24px auto;background:#ffffff;border-radius:14px;padding:32px;border:1px solid #e5e9f2;">
    <div style="font-size:13px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#3867e8;">{platform_name}</div>
    <h1 style="font-size:22px;margin:14px 0 10px;">{title}</h1>
    <div style="font-size:15px;line-height:1.6;color:#34405c;">{body_html}</div>
    <p style="font-size:12px;color:#8a94ad;margin-top:28px;">This is an automated message from {platform_name}. If you did not request it, you can ignore it or contact platform support.</p>
  </div>
</body></html>"""


def _button(url: str, label: str) -> str:
    return (
        f'<p style="margin:22px 0;"><a href="{url}" '
        'style="display:inline-block;background:#3867e8;color:#ffffff;text-decoration:none;'
        'padding:12px 22px;border-radius:10px;font-weight:600;">' + label + "</a></p>"
    )


def send_verification_email(to: str, full_name: str, link: str, platform_name: str = "HomeFlow") -> dict:
    html = _wrap(
        platform_name,
        "Verify your email address",
        f"<p>Hi {full_name},</p><p>Thanks for creating your {platform_name} account. "
        "Please verify your email address to activate your account.</p>"
        + _button(link, "Verify email address")
        + '<p style="font-size:13px;color:#8a94ad;">This link expires in 24 hours and can be used once. '
        f'If the button does not work, copy this link into your browser:<br><span style="word-break:break-all;">{link}</span></p>',
    )
    return send_email(to, f"Verify your {platform_name} account", html, f"Verify your email: {link}")


def send_password_reset_email(to: str, full_name: str, link: str, platform_name: str = "HomeFlow") -> dict:
    html = _wrap(
        platform_name,
        "Reset your password",
        f"<p>Hi {full_name},</p><p>We received a request to reset your {platform_name} password.</p>"
        + _button(link, "Reset password")
        + '<p style="font-size:13px;color:#8a94ad;">This link expires in 30 minutes and can be used once. '
        "If you did not request a password reset, you can safely ignore this email.</p>",
    )
    return send_email(to, f"Reset your {platform_name} password", html, f"Reset your password: {link}")


def send_email_change_verification(to: str, full_name: str, link: str, platform_name: str = "HomeFlow") -> dict:
    html = _wrap(
        platform_name,
        "Confirm your new email address",
        f"<p>Hi {full_name},</p><p>Please confirm this email address to use it for your {platform_name} account.</p>"
        + _button(link, "Confirm new email")
        + '<p style="font-size:13px;color:#8a94ad;">This link expires in 24 hours and can be used once.</p>',
    )
    return send_email(to, f"Confirm your new {platform_name} email address", html, f"Confirm email: {link}")


def send_security_notification(to: str, full_name: str, title: str, message: str, platform_name: str = "HomeFlow") -> dict:
    html = _wrap(
        platform_name,
        title,
        f"<p>Hi {full_name},</p><p>{message}</p>"
        '<p style="font-size:13px;color:#8a94ad;">If you did not expect this change, reset your password immediately and contact platform support.</p>',
    )
    return send_email(to, f"{platform_name} security notice: {title}", html, message)


def send_account_status_email(to: str, full_name: str, title: str, message: str, platform_name: str = "HomeFlow") -> dict:
    html = _wrap(platform_name, title, f"<p>Hi {full_name},</p><p>{message}</p>")
    return send_email(to, f"{platform_name} account update: {title}", html, message)


def send_support_access_notice(
    to: str, full_name: str, admin_name: str, reason: str, expires_at: str, platform_name: str = "HomeFlow"
) -> dict:
    html = _wrap(
        platform_name,
        "Read-only support access was opened",
        f"<p>Hi {full_name},</p><p>Platform administrator <strong>{admin_name}</strong> opened a "
        "time-limited, read-only support access session on your workspace because you enabled support "
        f"access consent in your settings.</p><p><strong>Reason given:</strong> {reason}</p>"
        f"<p><strong>Access expires:</strong> {expires_at} (UTC)</p>"
        "<p>Support access is read-only, cannot change your records, and is fully logged. "
        "You can withdraw consent or revoke the access at any time in Settings → Privacy &amp; support.</p>",
    )
    return send_email(to, f"{platform_name}: support access opened on your workspace", html, "Support access opened on your workspace.")
