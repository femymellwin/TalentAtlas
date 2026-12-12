"""Database sessions, persistent throttling, CSRF, Argon2id and RFC 6238 TOTP."""
import base64
from datetime import timedelta
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlsplit
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from .config import settings
from .db import get_db, utcnow
from .models import User, LoginSession, RateBucket, AuditEvent

ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = ph.hash("not-an-account-" + secrets.token_urlsafe(24))

def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

def password_hash(value: str) -> str:
    if not 15 <= len(value) <= 128:
        raise ValueError("Use a passphrase of 15-128 characters.")
    if value.lower() in {"passwordpassword", "123456789012345", "qwertyuiopasdfgh"}:
        raise ValueError("This password is too predictable.")
    return ph.hash(value)

def verify_password(value: str, encoded: str) -> bool:
    if encoded.startswith(("$2y$", "$2b$", "$2a$")):
        import bcrypt
        try:
            return bcrypt.checkpw(value.encode(), encoded.encode())
        except (ValueError, TypeError):
            return False
    try:
        return ph.verify(encoded, value)
    except (VerificationError, InvalidHashError):
        return False

def audit(db: Session, actor_id, action, entity_type, entity_id="", detail=None):
    db.add(AuditEvent(actor_id=actor_id, action=action, entity_type=entity_type,
                      entity_id=str(entity_id), detail=detail or {}))

def encrypt(value: str) -> str:
    return Fernet(settings.encryption_key.encode()).encrypt(value.encode()).decode()

def decrypt(value: str) -> str:
    return Fernet(settings.encryption_key.encode()).decrypt(value.encode()).decode()

def totp_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    b = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = b[-1] & 15
    code = (struct.unpack(">I", b[offset:offset + 4])[0] & 0x7fffffff) % 1_000_000
    return f"{code:06d}"

def verify_totp(secret: str, code: str, last_step: int = -1) -> int | None:
    if len(code) != 6 or not code.isdigit():
        return None
    step = int(time.time()) // 30
    for test_step in (step, step - 1, step + 1):
        if test_step > last_step and hmac.compare_digest(totp_at(secret, test_step), code):
            return test_step
    return None

def new_totp():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")

def totp_uri(secret, email, issuer="Talent Atlas"):
    return f"otpauth://totp/{quote(issuer)}:{quote(email)}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"

def throttle(db: Session, scope: str, key: str, limit=8, seconds=900):
    """Atomic bucket increment; scope keys are HMACed, not plaintext identities."""
    token = hmac.new(settings.secret_key.encode(), (scope + ":" + key).encode(), hashlib.sha256).hexdigest()
    if db.bind.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif db.bind.dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    now = utcnow()
    stmt = insert(RateBucket).values(key=token, window_start=now, count=0)
    if db.bind.dialect.name == "mysql":
        stmt = stmt.on_duplicate_key_update(key=stmt.inserted.key)
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=["key"])
    db.execute(stmt)
    row = db.scalar(select(RateBucket).where(RateBucket.key == token).with_for_update())
    if row.window_start < now - timedelta(seconds=seconds):
        row.window_start, row.count = now, 0
    row.count += 1
    blocked = row.count > limit
    db.commit()
    if blocked:
        raise HTTPException(429, "Too many attempts. Please try again after the cooldown.", headers={"Retry-After": str(seconds)})

def check_origin(request: Request):
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") != urlsplit(settings.base_url)._replace(path="", query="", fragment="").geturl():
        raise HTTPException(403, "Origin is not allowed.")

def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    raw = request.cookies.get(settings.cookie_name, "")
    if not raw or len(raw) > 150:
        raise HTTPException(401, "Please sign in.")
    session = db.get(LoginSession, digest(raw))
    now = utcnow()
    if not session or session.expires_at <= now or session.last_seen < now - timedelta(minutes=settings.idle_minutes):
        raise HTTPException(401, "Your session has expired. Please sign in.")
    user = db.get(User, session.user_id)
    if not user or not user.active:
        raise HTTPException(401, "This account is not active.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin(request)
        csrf = request.headers.get("x-csrf-token", "")
        if not csrf or not hmac.compare_digest(csrf, session.csrf_token):
            raise HTTPException(403, "The security token is missing or expired. Reload the page.")
    if session.last_seen < now - timedelta(minutes=3):
        session.last_seen = now
        db.commit()
    request.state.login_session = session
    request.state.user = user
    security_paths = {"/security", "/api/me", "/api/auth/logout", "/api/auth/password",
                      "/api/auth/mfa/start", "/api/auth/mfa/enable", "/api/auth/mfa/disable"}
    if user.force_password_change and request.scope["path"].removeprefix(settings.root_path) not in security_paths:
        raise HTTPException(428, "Change your temporary password before continuing.")
    if settings.require_admin_mfa and user.role == "admin" and not user.mfa_secret and request.scope["path"].removeprefix(settings.root_path) not in security_paths:
        raise HTTPException(428, "Set up two-factor authentication before continuing.")
    return user

def require_roles(*roles):
    async def dependency(user: User = Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(403, "Your role does not permit this action.")
        return user
    return dependency

writer = require_roles("admin", "recruiter")
admin = require_roles("admin")

def new_session(db, user):
    token = secrets.token_urlsafe(48)
    session = LoginSession(token_hash=digest(token), user_id=user.id,
                           csrf_token=secrets.token_urlsafe(32),
                           expires_at=utcnow() + timedelta(hours=settings.session_hours))
    db.add(session)
    return token, session

def revoke_sessions(db, user_id):
    db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
