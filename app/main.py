"""Application entrypoint. Use migrations and CLI bootstrap before starting HTTP."""
import hmac
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import select, text, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .config import settings, ROOT
from .db import get_db, SessionLocal
from .models import User, WorkspaceSettings, Candidate, Resume, WorkItem
from .security import current_user, admin
from .routers import auth, candidates, workspace
from .routers import admin as admin_routes
from .services.ai import AIUnavailable

log = logging.getLogger("atlas.http")

@asynccontextmanager
async def lifespan(app):
    settings.validate()
    yield

app = FastAPI(title="Talent Atlas", version="2.0.0", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan, root_path=settings.root_path)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
app.include_router(auth.router)
app.include_router(candidates.router)
app.include_router(workspace.router)
app.include_router(admin_routes.router)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "app" / "templates")

class BodyTooLarge(Exception):
    pass

class BodyLimitMiddleware:
    def __init__(self, app, limit=56 * 1024 * 1024):
        self.app, self.limit = app, limit
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope.get("headers", [])).get(b"content-length", b"0")
        try:
            too_large = int(length) > self.limit
        except ValueError:
            too_large = True
        if too_large:
            return await JSONResponse({"detail": "Request exceeds the upload limit."}, status_code=413)(scope, receive, send)
        received = 0
        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.limit:
                raise BodyTooLarge()
            return message
        try:
            await self.app(scope, bounded_receive, send)
        except BodyTooLarge:
            await JSONResponse({"detail": "Request exceeds the upload limit."}, status_code=413)(scope, receive, send)

app.add_middleware(BodyLimitMiddleware)

@app.middleware("http")
async def security_headers(request, call_next):
    request_id = secrets.token_hex(12)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
    if not request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    if settings.production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

@app.exception_handler(HTTPException)
async def http_error(request, exc):
    if request.scope["path"].removeprefix(settings.root_path).startswith("/api/") or request.url.path in {"/healthz", "/readyz", "/metrics"}:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
    if exc.status_code == 401:
        return RedirectResponse(settings.root_path + "/login", status_code=303)
    if exc.status_code == 428:
        return RedirectResponse(settings.root_path + "/security", status_code=303)
    return templates.TemplateResponse(request=request, name="error.html", context={"code": exc.status_code, "message": exc.detail}, status_code=exc.status_code)

@app.exception_handler(RequestValidationError)
@app.exception_handler(ValidationError)
async def validation_error(request, exc):
    return JSONResponse({"detail": [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()]}, status_code=422)

@app.exception_handler(ValueError)
async def value_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)

@app.exception_handler(IntegrityError)
async def conflict_error(request, exc):
    return JSONResponse({"detail": "This record conflicts with existing data. Refresh and review the duplicate or referenced record."}, status_code=409)

@app.exception_handler(AIUnavailable)
async def ai_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)

@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    log.error("Unhandled error on route %s: %s", request.scope.get("route"), type(exc).__name__)
    return JSONResponse({"detail": "The operation could not be completed. Contact your administrator."}, status_code=500)

@app.get("/healthz", include_in_schema=False)
def health():
    return {"status": "alive"}

@app.get("/readyz", include_in_schema=False)
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        if not db.get(WorkspaceSettings, 1):
            raise RuntimeError("Not initialized")
        return {"status": "ready"}
    except Exception as exc:
        raise HTTPException(503, "Database or application initialization unavailable.") from exc

@app.get("/metrics", include_in_schema=False)
def metrics(request: Request, db: Session = Depends(get_db)):
    header = request.headers.get("authorization", "")
    expected = "Bearer " + settings.metrics_token
    if not settings.metrics_token or not hmac.compare_digest(header, expected):
        raise HTTPException(401, "Metrics authentication required.")
    count = lambda model, *where: db.scalar(select(func.count()).select_from(model).where(*where)) or 0
    values = {"atlas_candidates_active": count(Candidate, Candidate.archived_at.is_(None)),
              "atlas_resumes_total": count(Resume), "atlas_work_queued": count(WorkItem, WorkItem.status == "queued"),
              "atlas_work_failed": count(WorkItem, WorkItem.status == "failed")}
    return Response("\n".join(f"# TYPE {k} gauge\n{k} {v}" for k, v in values.items()) + "\n", media_type="text/plain; version=0.0.4")

@app.get("/api/openapi.json", include_in_schema=False)
def protected_openapi(user: User = Depends(admin)):
    return app.openapi()

@app.get("/login", include_in_schema=False)
def login_page(request: Request):
    token = secrets.token_urlsafe(32)
    response = templates.TemplateResponse(request=request, name="login.html", context={"csrf": token})
    response.set_cookie("atlas_login_csrf", token, httponly=True, secure=settings.secure_cookies, samesite="strict", max_age=1800, path=settings.root_path + "/")
    return response

PAGES = {"/": ("dashboard", "Overview"), "/candidates": ("candidates", "Candidate explorer"),
         "/candidates/new": ("candidate-form", "Add candidate"), "/intake": ("intake", "Resume intake"),
         "/pools": ("pools", "Talent pools"), "/jobs": ("jobs", "Jobs & pipeline"),
         "/reminders": ("reminders", "Follow-ups"), "/analytics": ("analytics", "Insights & analytics"),
         "/saved-searches": ("saved-searches", "Saved searches"), "/admin": ("admin", "Administration"),
         "/audit": ("audit", "Audit trail"), "/security": ("security", "Account security")}

@app.get("/", include_in_schema=False)
@app.get("/candidates", include_in_schema=False)
@app.get("/candidates/new", include_in_schema=False)
@app.get("/intake", include_in_schema=False)
@app.get("/pools", include_in_schema=False)
@app.get("/jobs", include_in_schema=False)
@app.get("/reminders", include_in_schema=False)
@app.get("/analytics", include_in_schema=False)
@app.get("/saved-searches", include_in_schema=False)
@app.get("/admin", include_in_schema=False)
@app.get("/audit", include_in_schema=False)
@app.get("/security", include_in_schema=False)
def page(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    key, title = PAGES[request.scope["path"].removeprefix(settings.root_path) or "/"]
    if key in {"admin", "audit"} and user.role != "admin":
        raise HTTPException(403, "Administrator access required.")
    if key in {"intake", "candidate-form"} and user.role == "viewer":
        raise HTTPException(403, "Recruiter access required.")
    return shell(request, user, db, key, title)

@app.get("/candidates/{cid}/edit", include_in_schema=False)
def edit_page(cid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role == "viewer":
        raise HTTPException(403, "Recruiter access required.")
    from .services.candidates import get_candidate
    get_candidate(db, cid)
    return shell(request, user, db, "candidate-form", "Edit candidate", cid)

@app.get("/candidates/{cid}", include_in_schema=False)
def detail_page(cid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from .services.candidates import get_candidate
    c = get_candidate(db, cid)
    return shell(request, user, db, "candidate-detail", c.full_name, cid)

def shell(request, user, db, page, title, cid=None):
    ws = db.get(WorkspaceSettings, 1)
    context = {"page": page, "title": title, "candidate_id": cid,
               "user": jsonable_encoder(auth.user_json(user)), "csrf": request.state.login_session.csrf_token,
               "brand": ws.brand_name if ws else "Talent Atlas", "organization": ws.organization if ws else "Recruitment workspace",
               "environment": settings.environment, "evaluation": settings.evaluation, "admin_mfa_required": settings.require_admin_mfa}
    return templates.TemplateResponse(request=request, name="app.html", context=context)
