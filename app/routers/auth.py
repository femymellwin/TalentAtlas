import hmac
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from pydantic import Field
from ..db import get_db, utcnow
from ..models import User
from ..config import settings
from ..schemas import LoginIn, PasswordChange, StrictModel
from ..security import (current_user, throttle, verify_password, password_hash, DUMMY_HASH, audit,
                        check_origin, new_session, revoke_sessions, ph, encrypt, decrypt,
                        new_totp, totp_uri, verify_totp)

router = APIRouter(prefix="/api", tags=["Authentication"])

class PasswordProof(StrictModel):
    current_password: str = Field(max_length=128)
    code: str = Field(default="", max_length=8)

class CodeProof(StrictModel):
    code: str = Field(min_length=6, max_length=6)

def set_cookie(response, token):
    response.set_cookie(settings.cookie_name, token, httponly=True, secure=settings.secure_cookies,
                        samesite="lax", max_age=settings.session_hours * 3600, path=settings.root_path + "/")

def user_json(user):
    return {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role,
            "active": user.active, "mfa_enabled": bool(user.mfa_secret), "force_password_change": user.force_password_change,
            "last_login": user.last_login, "created_at": user.created_at}

@router.post("/auth/login")
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    check_origin(request)
    csrf_cookie = request.cookies.get("atlas_login_csrf", "")
    if not csrf_cookie or not hmac.compare_digest(csrf_cookie, data.csrf):
        raise HTTPException(403, "Reload the login page and try again.")
    ip = request.client.host if request.client else "unknown"
    throttle(db, "login_ip", ip, 35)
    throttle(db, "login_account", data.email.casefold(), 10)
    user = db.scalar(select(User).where(User.email == data.email.casefold()).with_for_update())
    valid = verify_password(data.password, user.password_hash if user else DUMMY_HASH)
    if user and user.mfa_secret and valid:
        step = verify_totp(decrypt(user.mfa_secret), data.otp, user.mfa_last_step)
        valid = step is not None
        if valid:
            user.mfa_last_step = step
    if not user or not user.active or not valid:
        audit(db, None, "auth.login_failed", "authentication")
        db.commit()
        raise HTTPException(401, "Sign-in failed. Check your email, password and authenticator code, where enabled.")
    if not user.password_hash.startswith("$argon2") or ph.check_needs_rehash(user.password_hash):
        user.password_hash = ph.hash(data.password)
    user.last_login = utcnow()
    token, session = new_session(db, user)
    audit(db, user.id, "auth.login", "user", user.id)
    db.commit()
    set_cookie(response, token)
    response.delete_cookie("atlas_login_csrf", path=settings.root_path + "/")
    restricted = user.force_password_change or (settings.require_admin_mfa and user.role == "admin" and not user.mfa_secret)
    return {"redirect": "/security" if restricted else "/", "user": user_json(user)}

@router.get("/me")
def me(request: Request, user: User = Depends(current_user)):
    return {"user": user_json(user), "csrf_token": request.state.login_session.csrf_token}

@router.post("/auth/logout")
def logout(request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(request.state.login_session)
    audit(db, user.id, "auth.logout", "user", user.id)
    db.commit()
    response.delete_cookie(settings.cookie_name, path=settings.root_path + "/")
    return {"ok": True}

@router.post("/auth/password")
def change_password(data: PasswordChange, request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    throttle(db, "password_change", str(user.id), 10)
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect.")
    if data.current_password == data.new_password:
        raise HTTPException(400, "Choose a different password.")
    user.password_hash = password_hash(data.new_password)
    user.force_password_change = False
    revoke_sessions(db, user.id)
    token, session = new_session(db, user)
    audit(db, user.id, "auth.password_changed", "user", user.id)
    db.commit()
    set_cookie(response, token)
    return {"ok": True, "csrf_token": session.csrf_token}

@router.post("/auth/mfa/start")
def mfa_start(data: PasswordProof, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    throttle(db, "mfa_setup", str(user.id), 10)
    if user.mfa_secret:
        raise HTTPException(409, "Two-factor authentication is already enabled.")
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect.")
    secret = new_totp()
    request.state.login_session.pending_mfa = encrypt(secret)
    db.commit()
    return {"secret": secret, "uri": totp_uri(secret, user.email)}

@router.post("/auth/mfa/enable")
def mfa_enable(data: CodeProof, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    throttle(db, "mfa_code", str(user.id), 10)
    pending = request.state.login_session.pending_mfa
    if not pending:
        raise HTTPException(400, "Start authenticator setup first.")
    secret = decrypt(pending)
    step = verify_totp(secret, data.code)
    if step is None:
        raise HTTPException(400, "The authenticator code is invalid or expired.")
    user.mfa_secret, user.mfa_last_step = pending, step
    request.state.login_session.pending_mfa = None
    audit(db, user.id, "auth.mfa_enabled", "user", user.id)
    db.commit()
    return {"ok": True}

@router.post("/auth/mfa/disable")
def mfa_disable(data: PasswordProof, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if settings.require_admin_mfa and user.role == "admin":
        raise HTTPException(403, "Administrator MFA is required by the deployment policy.")
    throttle(db, "mfa_disable", str(user.id), 10)
    if not user.mfa_secret or not verify_password(data.current_password, user.password_hash) or verify_totp(decrypt(user.mfa_secret), data.code, user.mfa_last_step) is None:
        raise HTTPException(400, "Password or authenticator code is incorrect.")
    user.mfa_secret = None
    revoke_sessions(db, user.id)
    audit(db, user.id, "auth.mfa_disabled", "user", user.id)
    db.commit()
    return {"ok": True, "sign_in_again": True}
