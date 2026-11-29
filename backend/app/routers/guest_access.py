import re
import uuid
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.auth import require_admin, supabase_user, user_email
from app.database import get_db
from app.guest_access import (
    InvitationError, generate_code, get_usable_invitation, grant_guest_access,
    hash_code, is_institute_email, normalize_code, utcnow, SUSPENDED_MESSAGE,
)
from app.mailer import MailError, send_guest_invitation
from app.models import AuditLog, GuestInvitation, Profile
from app.schemas import (
    GuestCheck, GuestCheckOut, GuestExtend, GuestInvitationCreate, GuestInvitationCreated,
    GuestInvitationOut, GuestOut, GuestRedeem, ProfileOut,
)

router = APIRouter(prefix="/guest-access", tags=["guest access"])

# Deliberately simple: one "@", a dot in the domain, and no spaces or line breaks (so an address can never inject mail headers).
EMAIL_PATTERN = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


def _invitation_status(inv: GuestInvitation) -> str:
    if not inv.is_active:
        return "revoked"
    if inv.expires_at <= utcnow():
        return "expired"
    if inv.used_count >= inv.max_uses:
        return "used_up"
    return "active"


def _invitation_out(inv: GuestInvitation) -> GuestInvitationOut:
    return GuestInvitationOut(
        id=inv.id, code_hint=inv.code_hint, email=inv.email, duration_days=inv.duration_days,
        max_uses=inv.max_uses, used_count=inv.used_count, expires_at=inv.expires_at,
        is_active=inv.is_active, note=inv.note, created_at=inv.created_at, status=_invitation_status(inv),
    )


def _guest_out(profile: Profile) -> GuestOut:
    expired = profile.expires_at is not None and profile.expires_at <= utcnow()
    return GuestOut(
        id=profile.id, full_name=profile.full_name, email=profile.email,
        account_status=profile.account_status, created_at=profile.created_at,
        expires_at=profile.expires_at, status="expired" if expired else "active",
    )


# ---------------------------------------------------------------- guests (no admin needed)

@router.post("/validate", response_model=GuestCheckOut)
def validate_code(payload: GuestCheck, db: Session = Depends(get_db)):
    """Public. The signup page calls this BEFORE creating the account, so a wrong code is
    reported straight away. It does not use up the code; that happens at first sign-in."""
    email = payload.email.strip().lower()
    if is_institute_email(email):
        return GuestCheckOut(valid=True)
    try:
        invitation = get_usable_invitation(db, payload.code, email)
    except InvitationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return GuestCheckOut(valid=True, duration_days=invitation.duration_days)


@router.post("/redeem", response_model=ProfileOut)
def redeem_code(payload: GuestRedeem, user: dict = Depends(supabase_user), db: Session = Depends(get_db)):
    """Signed-in user with no access (or expired guest access) enters a code to get guest access."""
    email = user_email(user)
    user_id = uuid.UUID(user["id"])
    if is_institute_email(email):
        raise HTTPException(status_code=400, detail="Your account does not need an invitation code.")
    now = utcnow()
    profile = db.get(Profile, user_id)
    if profile is not None:
        if profile.account_status != "active":
            raise HTTPException(status_code=403, detail=SUSPENDED_MESSAGE)
        if profile.user_type != "guest":
            raise HTTPException(status_code=400, detail="Your account does not need an invitation code.")
        if profile.expires_at is not None and profile.expires_at > now:
            raise HTTPException(status_code=400, detail="You already have active guest access.")
    try:
        invitation = get_usable_invitation(db, payload.code, email, lock=True)
    except InvitationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if profile is None:
        metadata = user.get("user_metadata") or {}
        profile = Profile(id=user_id, full_name=metadata.get("full_name") or metadata.get("name"),
                          email=email or None, role="student", account_status="active")
        db.add(profile)
    grant_guest_access(profile, invitation, now)
    try:
        db.flush()  # the profile row must exist before the audit row that points at it
        db.add(AuditLog(actor_id=user_id, action="guest.redeemed", entity_type="guest_invitation",
                        entity_id=invitation.id, details={"expires_at": profile.expires_at.isoformat()}))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Could not activate guest access. Please try again.")
    db.refresh(profile)
    return profile


# ---------------------------------------------------------------- admin: invitations

@router.post("/invitations", response_model=GuestInvitationCreated, status_code=201)
def create_invitation(payload: GuestInvitationCreate, db: Session = Depends(get_db), admin: Profile = Depends(require_admin)):
    email = payload.email.strip().lower() if payload.email and payload.email.strip() else None
    if email is not None:
        if not EMAIL_PATTERN.match(email):
            raise HTTPException(status_code=422, detail="Enter a valid guest email address, or leave it empty.")
        if is_institute_email(email):
            raise HTTPException(status_code=422, detail="Institute emails do not need an invitation.")
    max_uses = 1 if email else payload.max_uses  # an invitation tied to one email is single-use
    # Codes are random, so a collision is practically impossible; retry once anyway.
    for _ in range(3):
        code = generate_code()
        if db.scalar(select(GuestInvitation.id).where(GuestInvitation.code_hash == hash_code(normalize_code(code)))) is None:
            break
    else:
        raise HTTPException(status_code=500, detail="Could not generate a unique code. Please try again.")
    invitation = GuestInvitation(
        code_hash=hash_code(normalize_code(code)), code_hint=normalize_code(code)[-4:], email=email,
        duration_days=payload.duration_days, max_uses=max_uses,
        expires_at=utcnow() + timedelta(days=payload.valid_for_days),
        note=(payload.note or "").strip() or None, created_by=admin.id,
    )
    db.add(invitation)
    db.flush()
    db.add(AuditLog(actor_id=admin.id, action="guest_invitation.created", entity_type="guest_invitation",
                    entity_id=invitation.id, details={"email": email, "duration_days": payload.duration_days,
                                                      "max_uses": max_uses}))
    db.commit()
    db.refresh(invitation)

    # Email the code AFTER it is saved: a mail problem must never lose or block the invitation,
    # because the admin can still copy the code from the screen and send it by hand.
    email_sent, email_error = False, None
    if email:
        try:
            send_guest_invitation(email, code, invitation.duration_days, invitation.expires_at)
            email_sent = True
        except MailError as exc:
            email_error = str(exc)
    return GuestInvitationCreated(**_invitation_out(invitation).model_dump(), code=code,
                                  email_sent=email_sent, email_error=email_error)


@router.get("/invitations", response_model=list[GuestInvitationOut])
def list_invitations(db: Session = Depends(get_db), _admin: Profile = Depends(require_admin)):
    rows = db.scalars(select(GuestInvitation).order_by(GuestInvitation.created_at.desc())).all()
    return [_invitation_out(row) for row in rows]


@router.post("/invitations/{invitation_id}/revoke", response_model=GuestInvitationOut)
def revoke_invitation(invitation_id: uuid.UUID, db: Session = Depends(get_db), admin: Profile = Depends(require_admin)):
    invitation = db.get(GuestInvitation, invitation_id)
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    invitation.is_active = False  # guests who already redeemed it keep their access; use "Revoke access" for that
    db.add(AuditLog(actor_id=admin.id, action="guest_invitation.revoked", entity_type="guest_invitation", entity_id=invitation.id))
    db.commit()
    db.refresh(invitation)
    return _invitation_out(invitation)


# ---------------------------------------------------------------- admin: guests

@router.get("/guests", response_model=list[GuestOut])
def list_guests(db: Session = Depends(get_db), _admin: Profile = Depends(require_admin)):
    rows = db.scalars(select(Profile).where(Profile.user_type == "guest").order_by(Profile.expires_at.desc())).all()
    return [_guest_out(row) for row in rows]


def _get_guest(db: Session, guest_id: uuid.UUID) -> Profile:
    guest = db.get(Profile, guest_id)
    if guest is None or guest.user_type != "guest":
        raise HTTPException(status_code=404, detail="Guest not found")
    return guest


@router.post("/guests/{guest_id}/extend", response_model=GuestOut)
def extend_guest(guest_id: uuid.UUID, payload: GuestExtend, db: Session = Depends(get_db), admin: Profile = Depends(require_admin)):
    """Adds days to the guest's access. Works for expired and revoked guests too (counted from now)."""
    guest = _get_guest(db, guest_id)
    now = utcnow()
    base = guest.expires_at if guest.expires_at and guest.expires_at > now else now
    guest.expires_at = base + timedelta(days=payload.days)
    db.add(AuditLog(actor_id=admin.id, action="guest.extended", entity_type="profile", entity_id=guest.id,
                    details={"days": payload.days, "expires_at": guest.expires_at.isoformat()}))
    db.commit()
    db.refresh(guest)
    return _guest_out(guest)


@router.post("/guests/{guest_id}/revoke", response_model=GuestOut)
def revoke_guest(guest_id: uuid.UUID, db: Session = Depends(get_db), admin: Profile = Depends(require_admin)):
    """Ends the guest's access immediately. An admin can give it back with 'extend'."""
    guest = _get_guest(db, guest_id)
    guest.expires_at = utcnow()
    db.add(AuditLog(actor_id=admin.id, action="guest.revoked", entity_type="profile", entity_id=guest.id))
    db.commit()
    db.refresh(guest)
    return _guest_out(guest)
