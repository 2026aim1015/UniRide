"""Guest access rules in one place: who is a guest, invitation codes, and expiry.

Institute users (email ends with @<INSTITUTE_EMAIL_DOMAIN>) never expire.
Everyone else needs an invitation code from an admin and only has access until
profiles.expires_at. All checks run on the server; the frontend only mirrors them.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import GuestInvitation, Profile

# No 0/O/1/I so codes are easy to read out loud and type.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

INVALID_CODE_MESSAGE = "This invitation code is not valid for this email address, or it has expired."
NO_INVITE_MESSAGE = (
    "UniRide is open to IIT Ropar email addresses. Guests need an invitation code from an administrator."
)
EXPIRED_MESSAGE = "Your guest access has expired. Please contact a UniRide administrator to renew it."
SUSPENDED_MESSAGE = "Account is suspended"


class InvitationError(Exception):
    """The invitation code cannot be used (unknown, expired, used up, revoked or for another email)."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_institute_email(email: str | None) -> bool:
    domain = get_settings().institute_domain
    if not domain:  # guest mode switched off: every email behaves like an institute email
        return True
    return (email or "").strip().lower().rpartition("@")[2] == domain


def normalize_code(code: str) -> str:
    """Upper-case and drop spaces/dashes, so 'guest-abcd-efgh-jklm' and 'GUESTABCDEFGHJKLM' match."""
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def hash_code(normalized_code: str) -> str:
    return hashlib.sha256(normalized_code.encode()).hexdigest()


def generate_code() -> str:
    """A random code such as GUEST-8X29-K4QP-7TMD (about 60 bits of randomness)."""
    groups = ["".join(secrets.choice(CODE_ALPHABET) for _ in range(4)) for _ in range(3)]
    return "GUEST-" + "-".join(groups)


def get_usable_invitation(db: Session, code: str, email: str, *, lock: bool = False) -> GuestInvitation:
    """Return the invitation for this code if it can be redeemed by this email, else raise InvitationError.

    lock=True takes a row lock, so two people cannot redeem the last use of a code at the same time.
    """
    normalized = normalize_code(code)
    if len(normalized) < 8:
        raise InvitationError(INVALID_CODE_MESSAGE)
    query = select(GuestInvitation).where(GuestInvitation.code_hash == hash_code(normalized))
    if lock:
        query = query.with_for_update()
    invitation = db.scalars(query).first()
    # One message for every failure, so nobody can probe which codes exist.
    if (
        invitation is None
        or not invitation.is_active
        or invitation.expires_at <= utcnow()
        or invitation.used_count >= invitation.max_uses
        or (invitation.email is not None and invitation.email != (email or "").strip().lower())
    ):
        raise InvitationError(INVALID_CODE_MESSAGE)
    return invitation


def grant_guest_access(profile: Profile, invitation: GuestInvitation, now: datetime) -> None:
    """Turn a profile into a guest whose access ends duration_days from now. Caller commits."""
    profile.user_type = "guest"
    profile.expires_at = now + timedelta(days=invitation.duration_days)
    profile.invited_by = invitation.created_by
    invitation.used_count += 1


def check_access(profile: Profile) -> None:
    """Raise 403 when the profile is suspended or its (guest) access has run out."""
    if profile.account_status != "active":
        raise HTTPException(status_code=403, detail=SUSPENDED_MESSAGE)
    if profile.expires_at is not None and profile.expires_at <= utcnow():
        raise HTTPException(status_code=403, detail=EXPIRED_MESSAGE)
