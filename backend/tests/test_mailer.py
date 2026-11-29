"""Guest invitation email: message content and SMTP handling. No database and no real mail server needed."""
import smtplib
from datetime import datetime, timezone

import pytest

from app import mailer
from app.config import Settings

EXPIRES = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def make_settings(**overrides):
    values = dict(database_url="postgresql+psycopg://u:p@localhost/x", smtp_host="smtp.test", smtp_port=587,
                  smtp_user="bot@example.com", smtp_password="secret", smtp_from="", cors_origins="https://uniride.test/")
    values.update(overrides)
    return Settings(_env_file=None, **values)


class FakeSMTP:
    """Stands in for smtplib.SMTP / SMTP_SSL and records what the code does with it."""
    instances: list["FakeSMTP"] = []
    fail_login = False
    refuse_recipient = False

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.timeout, self.context = host, port, timeout, context
        self.calls, self.sent = [], []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append("quit")

    def ehlo(self):
        self.calls.append("ehlo")

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        if FakeSMTP.fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")
        self.calls.append(("login", user, password))

    def send_message(self, message):
        if FakeSMTP.refuse_recipient:
            raise smtplib.SMTPRecipientsRefused({"x": (550, b"no such user")})
        self.sent.append(message)


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.instances, FakeSMTP.fail_login, FakeSMTP.refuse_recipient = [], False, False
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(mailer, "get_settings", lambda: make_settings())
    return FakeSMTP


def test_invitation_email_contains_code_and_instructions(smtp):
    mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)
    (server,) = smtp.instances
    (message,) = server.sent
    assert message["To"] == "guest@gmail.com"
    assert "bot@example.com" in message["From"] and "UniRide" in message["From"]  # From falls back to SMTP_USER
    assert message["Subject"] == "Your UniRide guest invitation code"
    plain = message.get_body(("plain",)).get_content()
    html_part = message.get_body(("html",)).get_content()
    for body in (plain, html_part):
        assert "GUEST-ABCD-EFGH-JKLM" in body
        assert "3 days" in body
        assert "https://uniride.test" in body  # APP_URL empty -> first CORS origin, no trailing slash
        assert "07 Dec 2026, 05:30 PM IST" in body  # 12:00 UTC shown in Indian time


def test_one_day_is_singular(smtp):
    mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 1, EXPIRES)
    assert "1 day," in smtp.instances[0].sent[0].get_body(("plain",)).get_content()


def test_starttls_is_used_on_port_587_and_login_happens_after_it(smtp):
    mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)
    calls = smtp.instances[0].calls
    assert calls.index("starttls") < calls.index(("login", "bot@example.com", "secret"))
    assert smtp.instances[0].timeout == 15


def test_port_465_uses_ssl_without_starttls(smtp, monkeypatch):
    monkeypatch.setattr(mailer, "get_settings", lambda: make_settings(smtp_port=465))
    mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)
    assert "starttls" not in smtp.instances[0].calls and len(smtp.instances[0].sent) == 1


def test_explicit_from_address_wins(smtp, monkeypatch):
    monkeypatch.setattr(mailer, "get_settings", lambda: make_settings(smtp_from="noreply@uniride.test"))
    mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)
    assert "noreply@uniride.test" in smtp.instances[0].sent[0]["From"]


def test_not_configured_raises_a_friendly_error(monkeypatch):
    monkeypatch.setattr(mailer, "get_settings", lambda: make_settings(smtp_host=""))
    assert mailer.mail_is_configured() is False
    with pytest.raises(mailer.MailError, match="not set up"):
        mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)


def test_wrong_smtp_password_is_reported_without_leaking_it(smtp):
    smtp.fail_login = True
    with pytest.raises(mailer.MailError) as caught:
        mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)
    assert "username or password" in str(caught.value) and "secret" not in str(caught.value)


def test_rejected_recipient_is_reported(smtp):
    smtp.refuse_recipient = True
    with pytest.raises(mailer.MailError, match="rejected"):
        mailer.send_guest_invitation("nobody@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)


def test_unreachable_server_is_reported(monkeypatch):
    def boom(*args, **kwargs):
        raise TimeoutError("timed out")
    monkeypatch.setattr(mailer.smtplib, "SMTP", boom)
    monkeypatch.setattr(mailer, "get_settings", lambda: make_settings())
    with pytest.raises(mailer.MailError, match="Could not reach"):
        mailer.send_guest_invitation("guest@gmail.com", "GUEST-ABCD-EFGH-JKLM", 3, EXPIRES)
