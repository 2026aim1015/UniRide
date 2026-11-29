import uuid
import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.guest_access import (
    NO_INVITE_MESSAGE, InvitationError, check_access, get_usable_invitation,
    grant_guest_access, is_institute_email, utcnow,
)
from app.models import AuditLog, Profile

# Makes the "Authorize" button appear in /docs. auto_error=False keeps our own 401 message.
bearer_scheme = HTTPBearer(auto_error=False)

def bearer_token(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> str:
    if credentials is None or not credentials.credentials.strip():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bearer token required")
    return credentials.credentials.strip()

def supabase_user(token: str = Depends(bearer_token)) -> dict:
    """Ask Supabase who owns this token. Does NOT look at our profiles table or guest expiry."""
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(status_code=503, detail="Supabase authentication is not configured")
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
            headers={"apikey": settings.supabase_anon_key, "Authorization": f"Bearer {token}"},
            timeout=8.0,
        )
        if response.status_code != 200:
            raise HTTPException(status_code=401, detail="Invalid or expired Supabase token")
        user = response.json()
        uuid.UUID(user["id"])
        return user
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Supabase validation error: {type(exc).__name__}: {exc}")
        raise HTTPException(
            status_code=401,
            detail="Could not validate Supabase token",
        )

def user_email(user: dict) -> str:
    return (user.get("email") or "").strip().lower()

def _create_profile(db: Session, user: dict, user_id: uuid.UUID) -> Profile:
    """First request from a new Supabase user. Institute emails get a permanent profile;
    anyone else must have signed up with a valid guest invitation code."""
    metadata = user.get("user_metadata") or {}
    email = user_email(user)
    profile = Profile(
        id=user_id,
        full_name=metadata.get("full_name") or metadata.get("name"),
        email=email or None,
        role="student",
        account_status="active",
    )
    audit = None
    if not is_institute_email(email):
        code = metadata.get("invite_code")
        if not code:
            raise HTTPException(status_code=403, detail=NO_INVITE_MESSAGE)
        try:
            invitation = get_usable_invitation(db, str(code), email, lock=True)
        except InvitationError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        grant_guest_access(profile, invitation, utcnow())
        audit = AuditLog(actor_id=user_id, action="guest.activated", entity_type="guest_invitation",
                         entity_id=invitation.id, details={"expires_at": profile.expires_at.isoformat()})
    db.add(profile)
    try:
        db.flush()  # the profile row must exist before the audit row that points at it
        if audit is not None:
            db.add(audit)
        db.commit()
        db.refresh(profile)
    except Exception:
        db.rollback()
        profile = db.get(Profile, user_id)
        if profile is None:
            raise HTTPException(status_code=500, detail="Could not create user profile")
    return profile

def current_profile(user: dict = Depends(supabase_user), db: Session = Depends(get_db)) -> Profile:
    user_id = uuid.UUID(user["id"])
    profile = db.get(Profile, user_id)
    if profile is None:
        profile = _create_profile(db, user, user_id)
    elif user_email(user) and profile.email != user_email(user):
        # Fill in / refresh the email so admins can recognise people. Best effort only.
        try:
            profile.email = user_email(user)
            db.commit()
        except Exception:
            db.rollback()
    check_access(profile)  # suspended, or guest access expired
    return profile

def require_admin(profile: Profile = Depends(current_profile)) -> Profile:
    if profile.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return profile
