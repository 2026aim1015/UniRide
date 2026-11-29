"""Sends the guest invitation email through any SMTP server (Gmail, Brevo, Resend, SES, ...).

Standard library only. If SMTP is not configured, or the server refuses the message, a MailError
with a short, safe-to-show message is raised. The caller decides what to do (the invitation is
already saved by then, so a mail problem never loses a code).
"""
import html
import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from app.config import get_settings

logger = logging.getLogger("uniride.mail")
IST = timezone(timedelta(hours=5, minutes=30), "IST")


class MailError(Exception):
    """The email could not be sent. str(exc) is a friendly message for the admin."""


def mail_is_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host.strip() and (s.smtp_from.strip() or s.smtp_user.strip()))


def _security(settings) -> str:
    mode = settings.smtp_security.strip().lower()
    if mode in ("ssl", "starttls", "none"):
        return mode
    return "ssl" if settings.smtp_port == 465 else "starttls"


def send_email(to: str, subject: str, text_body: str, html_body: str | None = None) -> None:
    settings = get_settings()
    if not mail_is_configured():
        raise MailError("Email sending is not set up on the server (SMTP_HOST / SMTP_FROM are empty).")
    sender = settings.smtp_from.strip() or settings.smtp_user.strip()

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((settings.smtp_from_name, sender)) if settings.smtp_from_name else sender
    message["To"] = to
    message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or None)
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    security = _security(settings)
    try:
        context = ssl.create_default_context()
        if security == "ssl":
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port,
                                      timeout=settings.smtp_timeout_seconds, context=context)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds)
        with server:
            server.ehlo()
            if security == "starttls":
                server.starttls(context=context)
                server.ehlo()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        logger.error("SMTP login refused: %s", exc.smtp_code)
        raise MailError("The email server refused the SMTP username or password.") from exc
    except smtplib.SMTPRecipientsRefused as exc:
        logger.warning("SMTP recipient refused")
        raise MailError("The email server rejected the guest's email address.") from exc
    except (smtplib.SMTPException, OSError) as exc:  # OSError covers timeouts, DNS and TLS problems
        logger.error("SMTP send failed: %s", type(exc).__name__)
        raise MailError("Could not reach the email server. Check the SMTP settings on the server.") from exc


def _format_time(value: datetime) -> str:
    return value.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


def send_guest_invitation(to: str, code: str, duration_days: int, expires_at: datetime) -> None:
    """Email the plain invitation code to the guest it was made for."""
    settings = get_settings()
    site = settings.frontend_url
    days = f"{duration_days} day{'' if duration_days == 1 else 's'}"
    until = _format_time(expires_at)

    text_body = (
        "Hello,\n\n"
        "You have been invited to use UniRide, the IIT Ropar campus bicycle-sharing app.\n\n"
        f"Your invitation code:  {code}\n\n"
        "How to get in:\n"
        f"  1. Open {site or 'the UniRide website'}\n"
        "  2. Choose \"Create account\" and sign up with THIS email address (the code only works with it).\n"
        "  3. Type the invitation code when asked.\n"
        "  4. Open the confirmation email we send you, click the link, then sign in.\n\n"
        f"Your guest access lasts {days}, counted from your first sign-in.\n"
        f"Please use the code before {until}.\n\n"
        "Keep this code private. If you did not expect this email, you can ignore it.\n"
    )
    safe_code, safe_site = html.escape(code), html.escape(site)
    link = f'<a href="{safe_site}">{safe_site}</a>' if site else "the UniRide website"
    html_body = f"""<div style="font-family:Arial,Helvetica,sans-serif;max-width:520px;margin:auto;color:#1f2937">
<h2 style="margin:0 0 12px">You are invited to UniRide</h2>
<p>You have been invited to use UniRide, the IIT Ropar campus bicycle-sharing app.</p>
<p style="margin:18px 0 6px">Your invitation code:</p>
<p style="font-size:22px;font-weight:700;letter-spacing:1px;background:#f3f4f6;padding:12px 16px;border-radius:8px;display:inline-block;margin:0">{safe_code}</p>
<ol style="line-height:1.6;padding-left:20px">
<li>Open {link}</li>
<li>Choose <strong>Create account</strong> and sign up with <strong>this email address</strong> (the code only works with it).</li>
<li>Type the invitation code when asked.</li>
<li>Open the confirmation email we send you, click the link, then sign in.</li>
</ol>
<p>Your guest access lasts <strong>{html.escape(days)}</strong>, counted from your first sign-in.<br>
Please use the code before <strong>{html.escape(until)}</strong>.</p>
<p style="color:#6b7280;font-size:13px">Keep this code private. If you did not expect this email, you can ignore it.</p>
</div>"""
    send_email(to, "Your UniRide guest invitation code", text_body, html_body)
