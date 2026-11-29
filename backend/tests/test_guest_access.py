"""Guest access: invitation codes, temporary accounts and automatic expiry.

Only Supabase's "who is this token?" answer is faked (X-Test-* headers). The real
current_profile() runs, so profile creation, invitation redemption and the expiry
check are all tested for real against PostgreSQL.
"""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="set TEST_DATABASE_URL to run the API tests"
)

API = "/api/v1"


@pytest.fixture(scope="module")
def env():
    from app import auth
    from app.database import SessionLocal, engine
    from app.main import app
    from app.models import Profile

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(cfg, "head")

    def fake_supabase_user(request: Request):
        user_id = request.headers.get("x-test-user")
        if not user_id:
            raise HTTPException(status_code=401, detail="Bearer token required")
        metadata = {"full_name": "Test Person"}
        if request.headers.get("x-test-invite"):
            metadata["invite_code"] = request.headers["x-test-invite"]
        return {"id": user_id, "email": request.headers.get("x-test-email", ""), "user_metadata": metadata}

    app.dependency_overrides[auth.supabase_user] = fake_supabase_user

    admin_id = uuid.uuid4()
    with SessionLocal() as db:
        db.add(Profile(id=admin_id, full_name="Admin", email="admin@iitrpr.ac.in", role="admin"))
        db.commit()
    yield TestClient(app), str(admin_id), SessionLocal
    app.dependency_overrides.clear()


def who(user_id, email, code=None):
    headers = {"X-Test-User": str(user_id), "X-Test-Email": email}
    if code:
        headers["X-Test-Invite"] = code
    return headers


def make_invitation(client, admin_id, **body):
    body = {"duration_days": 3, **body}
    response = client.post(f"{API}/guest-access/invitations", headers=who(admin_id, "admin@iitrpr.ac.in"), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_institute_user_gets_permanent_access(env):
    client, _, _ = env
    uid = uuid.uuid4()
    response = client.get(f"{API}/profiles/me", headers=who(uid, "Student@IITRPR.ac.in"))
    assert response.status_code == 200
    body = response.json()
    assert body["user_type"] == "institutional" and body["expires_at"] is None
    assert body["email"] == "student@iitrpr.ac.in"


def test_subdomain_lookalike_is_not_an_institute_email(env):
    client, _, _ = env
    for email in ("x@iitrpr.ac.in.evil.com", "x@notiitrpr.ac.in", "iitrpr.ac.in@gmail.com"):
        response = client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), email))
        assert response.status_code == 403, email


def test_outsider_without_code_is_blocked_and_no_profile_is_created(env):
    client, _, SessionLocal = env
    from app.models import Profile
    uid = uuid.uuid4()
    response = client.get(f"{API}/profiles/me", headers=who(uid, "visitor@gmail.com"))
    assert response.status_code == 403
    assert "invitation code" in response.json()["detail"]
    with SessionLocal() as db:
        assert db.get(Profile, uid) is None


def test_guest_with_valid_code_gets_temporary_access(env):
    client, admin_id, SessionLocal = env
    from app.models import GuestInvitation, Profile
    created = make_invitation(client, admin_id, duration_days=3)
    code = created["code"]
    assert created["status"] == "active" and code.startswith("GUEST-")

    uid = uuid.uuid4()
    before = datetime.now(timezone.utc)
    response = client.get(f"{API}/profiles/me", headers=who(uid, "visitor@gmail.com", code.lower()))  # case does not matter
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user_type"] == "guest"
    expires = datetime.fromisoformat(body["expires_at"])
    assert timedelta(days=2, hours=23) < expires - before < timedelta(days=3, hours=1)

    with SessionLocal() as db:
        invitation = db.get(GuestInvitation, uuid.UUID(created["id"]))
        assert invitation.used_count == 1
        assert code not in (invitation.code_hash, invitation.code_hint)  # plain code is never stored
        assert db.get(Profile, uid).invited_by == uuid.UUID(admin_id)

    # Single-use: a second person cannot reuse it.
    again = client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), "other@gmail.com", code))
    assert again.status_code == 403
    # Already-created guest keeps working with no code in later requests.
    assert client.get(f"{API}/profiles/me", headers=who(uid, "visitor@gmail.com")).status_code == 200


def test_email_bound_invitation_only_works_for_that_email(env):
    client, admin_id, _ = env
    created = make_invitation(client, admin_id, email="Guest@Gmail.com", max_uses=5)
    assert created["email"] == "guest@gmail.com" and created["max_uses"] == 1
    wrong = client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), "someone@gmail.com", created["code"]))
    assert wrong.status_code == 403
    right = client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), "guest@gmail.com", created["code"]))
    assert right.status_code == 200


def test_multi_use_code_stops_at_max_uses(env):
    client, admin_id, _ = env
    code = make_invitation(client, admin_id, max_uses=2)["code"]
    results = [client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), f"p{i}@gmail.com", code)).status_code for i in range(3)]
    assert results == [200, 200, 403]


def test_last_use_cannot_be_redeemed_twice_at_once(env):
    client, admin_id, _ = env
    code = make_invitation(client, admin_id)["code"]

    def attempt(i):
        return client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), f"race{i}@gmail.com", code)).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(attempt, range(6)))
    assert statuses.count(200) == 1 and statuses.count(403) == 5


def test_revoked_and_expired_invitations_do_not_work(env):
    client, admin_id, SessionLocal = env
    from app.models import GuestInvitation
    admin = who(admin_id, "admin@iitrpr.ac.in")
    revoked = make_invitation(client, admin_id)
    assert client.post(f"{API}/guest-access/invitations/{revoked['id']}/revoke", headers=admin).json()["status"] == "revoked"
    assert client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), "r@gmail.com", revoked["code"])).status_code == 403

    old = make_invitation(client, admin_id)
    with SessionLocal() as db:
        db.get(GuestInvitation, uuid.UUID(old["id"])).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), "o@gmail.com", old["code"])).status_code == 403


def test_validate_endpoint_is_public_and_does_not_use_up_the_code(env):
    client, admin_id, SessionLocal = env
    from app.models import GuestInvitation
    created = make_invitation(client, admin_id, duration_days=7)
    ok = client.post(f"{API}/guest-access/validate", json={"email": "v@gmail.com", "code": created["code"]})
    assert ok.status_code == 200 and ok.json() == {"valid": True, "duration_days": 7}
    bad = client.post(f"{API}/guest-access/validate", json={"email": "v@gmail.com", "code": "GUEST-AAAA-BBBB-CCCC"})
    assert bad.status_code == 400
    assert client.post(f"{API}/guest-access/validate", json={"email": "s@iitrpr.ac.in", "code": "x"}).json()["valid"] is True
    with SessionLocal() as db:
        assert db.get(GuestInvitation, uuid.UUID(created["id"])).used_count == 0


def test_guest_is_blocked_after_expiry_and_admin_can_extend_or_revoke(env):
    client, admin_id, SessionLocal = env
    from app.models import Profile
    admin = who(admin_id, "admin@iitrpr.ac.in")
    code = make_invitation(client, admin_id, duration_days=1)["code"]
    uid = uuid.uuid4()
    guest = who(uid, "temp@gmail.com", code)
    assert client.get(f"{API}/bicycles", headers=guest).status_code == 200

    with SessionLocal() as db:  # pretend a day has passed
        db.get(Profile, uid).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    blocked = client.get(f"{API}/bicycles", headers=guest)
    assert blocked.status_code == 403 and "expired" in blocked.json()["detail"]

    listing = client.get(f"{API}/guest-access/guests", headers=admin).json()
    assert [g["status"] for g in listing if g["id"] == str(uid)] == ["expired"]

    extended = client.post(f"{API}/guest-access/guests/{uid}/extend", headers=admin, json={"days": 2})
    assert extended.status_code == 200 and extended.json()["status"] == "active"
    assert client.get(f"{API}/bicycles", headers=guest).status_code == 200

    assert client.post(f"{API}/guest-access/guests/{uid}/revoke", headers=admin).json()["status"] == "expired"
    assert client.get(f"{API}/bicycles", headers=guest).status_code == 403


def test_expired_guest_can_redeem_a_new_code_but_active_guest_cannot(env):
    client, admin_id, SessionLocal = env
    from app.models import Profile
    uid = uuid.uuid4()
    first = make_invitation(client, admin_id, duration_days=1)["code"]
    guest = who(uid, "again@gmail.com", first)
    assert client.get(f"{API}/profiles/me", headers=guest).status_code == 200

    second = make_invitation(client, admin_id, duration_days=5)["code"]
    still_active = client.post(f"{API}/guest-access/redeem", headers=who(uid, "again@gmail.com"), json={"code": second})
    assert still_active.status_code == 400

    with SessionLocal() as db:
        db.get(Profile, uid).expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
    assert client.get(f"{API}/profiles/me", headers=who(uid, "again@gmail.com")).status_code == 403
    renewed = client.post(f"{API}/guest-access/redeem", headers=who(uid, "again@gmail.com"), json={"code": second})
    assert renewed.status_code == 200 and renewed.json()["user_type"] == "guest"
    assert client.get(f"{API}/profiles/me", headers=who(uid, "again@gmail.com")).status_code == 200


def test_signed_in_outsider_can_redeem_code_to_get_access(env):
    client, admin_id, _ = env
    uid = uuid.uuid4()
    me = who(uid, "late@gmail.com")
    assert client.get(f"{API}/profiles/me", headers=me).status_code == 403
    bad = client.post(f"{API}/guest-access/redeem", headers=me, json={"code": "GUEST-AAAA-BBBB-CCCC"})
    assert bad.status_code == 400
    code = make_invitation(client, admin_id)["code"]
    assert client.post(f"{API}/guest-access/redeem", headers=me, json={"code": code}).status_code == 200
    assert client.get(f"{API}/profiles/me", headers=me).status_code == 200


def test_institute_users_cannot_use_redeem(env):
    client, admin_id, _ = env
    code = make_invitation(client, admin_id)["code"]
    response = client.post(f"{API}/guest-access/redeem", headers=who(uuid.uuid4(), "s@iitrpr.ac.in"), json={"code": code})
    assert response.status_code == 400


def test_existing_profiles_keep_working(env):
    """People who registered before guest mode (default user_type = institutional) are not locked out."""
    client, _, SessionLocal = env
    from app.models import Profile
    uid = uuid.uuid4()
    with SessionLocal() as db:
        db.add(Profile(id=uid, full_name="Old User", role="student"))
        db.commit()
    assert client.get(f"{API}/profiles/me", headers=who(uid, "old@gmail.com")).status_code == 200


def test_only_admins_manage_guest_access(env):
    client, admin_id, _ = env
    student = who(uuid.uuid4(), "s2@iitrpr.ac.in")
    assert client.get(f"{API}/profiles/me", headers=student).status_code == 200
    assert client.post(f"{API}/guest-access/invitations", headers=student, json={"duration_days": 3}).status_code == 403
    assert client.get(f"{API}/guest-access/invitations", headers=student).status_code == 403
    assert client.get(f"{API}/guest-access/guests", headers=student).status_code == 403
    assert client.post(f"{API}/guest-access/invitations", json={"duration_days": 3}).status_code == 401


def test_invitation_input_validation(env):
    client, admin_id, _ = env
    admin = who(admin_id, "admin@iitrpr.ac.in")
    url = f"{API}/guest-access/invitations"
    assert client.post(url, headers=admin, json={"duration_days": 0}).status_code == 422
    assert client.post(url, headers=admin, json={"duration_days": 366}).status_code == 422
    assert client.post(url, headers=admin, json={"duration_days": 3, "email": "not-an-email"}).status_code == 422
    assert client.post(url, headers=admin, json={"duration_days": 3, "email": "x@iitrpr.ac.in"}).status_code == 422
    listing = client.get(url, headers=admin)
    assert listing.status_code == 200 and all("code" not in item for item in listing.json())


def test_invitation_with_email_is_emailed_to_the_guest(env, monkeypatch):
    from app.routers import guest_access as router_module
    client, admin_id, _ = env
    sent = []
    monkeypatch.setattr(router_module, "send_guest_invitation", lambda *args: sent.append(args))
    created = make_invitation(client, admin_id, email="  Visitor@Gmail.com ", duration_days=5)
    assert created["email_sent"] is True and created["email_error"] is None
    assert len(sent) == 1
    to, code, days, expires_at = sent[0]
    assert to == "visitor@gmail.com" and code == created["code"] and days == 5 and expires_at is not None
    # The emailed code is the real one.
    ok = client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), "visitor@gmail.com", code))
    assert ok.status_code == 200


def test_mail_failure_does_not_lose_the_invitation(env, monkeypatch):
    from app.mailer import MailError
    from app.routers import guest_access as router_module
    client, admin_id, _ = env

    def broken(*args):
        raise MailError("Could not reach the email server. Check the SMTP settings on the server.")

    monkeypatch.setattr(router_module, "send_guest_invitation", broken)
    created = make_invitation(client, admin_id, email="visitor2@gmail.com")
    assert created["email_sent"] is False and "email server" in created["email_error"]
    assert client.get(f"{API}/profiles/me", headers=who(uuid.uuid4(), "visitor2@gmail.com", created["code"])).status_code == 200
    listed = client.get(f"{API}/guest-access/invitations", headers=who(admin_id, "admin@iitrpr.ac.in")).json()
    assert any(item["email"] == "visitor2@gmail.com" for item in listed)


def test_invitation_without_email_sends_nothing(env, monkeypatch):
    from app.routers import guest_access as router_module
    client, admin_id, _ = env
    monkeypatch.setattr(router_module, "send_guest_invitation", lambda *args: pytest.fail("no email expected"))
    created = make_invitation(client, admin_id)
    assert created["email_sent"] is False and created["email_error"] is None


def test_email_with_line_break_is_refused(env):
    client, admin_id, _ = env
    admin = who(admin_id, "admin@iitrpr.ac.in")
    bad = client.post(f"{API}/guest-access/invitations", headers=admin,
                      json={"duration_days": 3, "email": "a@gmail.com\nBcc: boss@gmail.com"})
    assert bad.status_code == 422
