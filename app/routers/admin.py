from datetime import timedelta
import secrets
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import select, func, or_, update, delete
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db, utcnow
from ..models import (User, WorkspaceSettings, Source, City, Region, Country, Candidate,
                      WorkItem, WorkerHeartbeat, AuditEvent, Resume, LoginSession, CandidateEmbedding)
from ..schemas import UserIn, UserUpdate, SettingsIn, StrictModel
from ..security import admin, password_hash, revoke_sessions, audit
from .auth import user_json

router = APIRouter(prefix="/api/admin", tags=["Administration"])

class SourceIn(StrictModel):
    name: str = Field(min_length=2, max_length=80)
    is_referral: bool = False

class LocationIn(StrictModel):
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    region_name: str = Field(default="", max_length=160)
    region_code: str = Field(default="", max_length=32)
    city_name: str = Field(min_length=2, max_length=180)
    aliases: str = Field(default="", max_length=400)

@router.get("/users")
def users(user: User = Depends(admin), db: Session = Depends(get_db)):
    return [user_json(u) for u in db.scalars(select(User).order_by(User.full_name))]

@router.post("/users", status_code=201)
def create_user(data: UserIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    if not data.email:
        raise HTTPException(422, "Email is required.")
    temporary = secrets.token_urlsafe(20)
    new = User(**data.model_dump(), password_hash=password_hash(temporary), force_password_change=True)
    db.add(new)
    db.flush()
    audit(db, user.id, "user.created", "user", new.id, {"role": new.role})
    db.commit()
    return {"user": user_json(new), "temporary_password": temporary,
            "message": "Share this once through a secure channel. The user must change it on first sign-in."}

@router.patch("/users/{uid}")
def update_user(uid: int, data: UserUpdate, user: User = Depends(admin), db: Session = Depends(get_db)):
    # Serialize administrator changes; never deactivate/demote the last active admin.
    active_admins = list(db.scalars(select(User).where(User.role == "admin", User.active.is_(True)).order_by(User.id).with_for_update()))
    target = db.get(User, uid)
    if not target:
        raise HTTPException(404, "User not found.")
    removing_admin = (data.active is False) or (data.role is not None and data.role != "admin")
    if target.role == "admin" and target.active and removing_admin and len(active_admins) <= 1:
        raise HTTPException(409, "The last active administrator cannot be disabled or demoted.")
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(target, key, value)
    revoke_sessions(db, uid)
    audit(db, user.id, "user.updated", "user", uid, {"fields": list(data.model_fields_set)})
    db.commit()
    return {"user": user_json(target), "sessions_revoked": True}

@router.post("/users/{uid}/reset-password")
def reset_password(uid: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    if uid == user.id:
        raise HTTPException(400, "Use the Security page to change your own password.")
    target = db.get(User, uid)
    if not target:
        raise HTTPException(404, "User not found.")
    temporary = secrets.token_urlsafe(20)
    target.password_hash, target.force_password_change = password_hash(temporary), True
    revoke_sessions(db, uid)
    audit(db, user.id, "user.password_reset", "user", uid)
    db.commit()
    return {"temporary_password": temporary, "message": "Existing sessions were revoked. The user must change this password at sign-in."}

@router.get("/settings")
def workspace_settings(user: User = Depends(admin), db: Session = Depends(get_db)):
    ws = db.get(WorkspaceSettings, 1)
    return {key: getattr(ws, key) for key in SettingsIn.model_fields}

@router.put("/settings")
def update_settings(data: SettingsIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    ws = db.get(WorkspaceSettings, 1)
    if data.semantic_enabled and not data.ai_enabled:
        raise HTTPException(422, "Enable local AI before enabling semantic search.")
    if ws.embedding_model != data.embedding_model:
        db.execute(delete(CandidateEmbedding))
    for key, value in data.model_dump().items():
        setattr(ws, key, value)
    audit(db, user.id, "workspace.settings_updated", "workspace", 1)
    db.commit()
    return {"ok": True}

@router.post("/sources", status_code=201)
def create_source(data: SourceIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    if db.scalar(select(Source).where(Source.name.ilike(data.name))):
        raise HTTPException(409, "This source already exists.")
    source = Source(**data.model_dump())
    db.add(source)
    db.flush()
    audit(db, user.id, "source.created", "source", source.id)
    db.commit()
    return {"id": source.id}

@router.post("/locations", status_code=201)
def create_location(data: LocationIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    if not db.get(Country, data.country_code):
        raise HTTPException(422, "Select a known country.")
    region = None
    if data.region_name:
        q = select(Region).where(Region.country_code == data.country_code, Region.name.ilike(data.region_name))
        if data.region_code:
            q = q.where(Region.code == data.region_code)
        matches = list(db.scalars(q))
        if len(matches) > 1:
            raise HTTPException(422, "This region name is ambiguous. Specify its region code.")
        region = matches[0] if matches else None
        if not region:
            region = Region(country_code=data.country_code, name=data.region_name, code=data.region_code)
            db.add(region)
            db.flush()
    if db.scalar(select(City).where(City.country_code == data.country_code, City.region_id == (region.id if region else None), City.name.ilike(data.city_name))):
        raise HTTPException(409, "This city already exists in the selected region.")
    city = City(country_code=data.country_code, region_id=region.id if region else None, name=data.city_name, aliases=data.aliases)
    db.add(city)
    db.flush()
    audit(db, user.id, "location.created", "city", city.id)
    db.commit()
    return {"id": city.id}

@router.get("/health")
def service_health(user: User = Depends(admin), db: Session = Depends(get_db)):
    count = lambda model: db.scalar(select(func.count()).select_from(model)) or 0
    beat = db.scalar(select(func.max(WorkerHeartbeat.last_seen)))
    ws = db.get(WorkspaceSettings, 1)
    ollama = {"status": "disabled", "models": []}
    if ws.ai_enabled:
        try:
            with httpx.Client(timeout=3, trust_env=False) as client:
                r = client.get(settings.ollama_url + "/api/tags")
                r.raise_for_status()
                ollama = {"status": "reachable", "models": [m.get("name", "") for m in r.json().get("models", [])]}
        except Exception:
            ollama = {"status": "unreachable", "models": []}
    return {"database": db.bind.dialect.name, "worker_last_seen": beat,
            "worker_healthy": bool(beat and beat > utcnow() - timedelta(minutes=3)),
            "malware_scan_required": settings.scan_required, "admin_mfa_required": settings.require_admin_mfa,
            "countries": count(Country), "regions": count(Region), "cities": count(City),
            "india_cities": db.scalar(select(func.count()).select_from(City).where(City.country_code == "IN")),
            "indexed_candidates": count(CandidateEmbedding), "ollama": ollama, "geo_manifest": ws.geo_manifest,
            "note": "A reachable service is not a load test or security certification."}

@router.get("/work-items")
def work_items(user: User = Depends(admin), db: Session = Depends(get_db)):
    return [{"id": w.id, "kind": w.kind, "status": w.status, "attempts": w.attempts,
             "error": w.error, "created_at": w.created_at, "payload": w.payload} for w in db.scalars(select(WorkItem).order_by(WorkItem.id.desc()).limit(150))]

@router.post("/work-items/{wid}/retry")
def retry_job(wid: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    w = db.scalar(select(WorkItem).where(WorkItem.id == wid).with_for_update())
    if not w:
        raise HTTPException(404, "Work item not found.")
    if w.status not in {"failed", "done"}:
        raise HTTPException(409, "This task is already queued or running.")
    if w.kind == "import_csv":
        from ..models import ImportBatch
        b = db.get(ImportBatch, w.payload["batch_id"])
        if not b or not b.csv_blob:
            raise HTTPException(409, "The applied import's temporary input was cleaned up; upload a new batch.")
    w.status, w.attempts, w.available_at, w.error = "queued", 0, utcnow(), ""
    audit(db, user.id, "work_item.retried", "work_item", wid)
    db.commit()
    return {"ok": True}

@router.post("/reindex")
def queue_embeddings(user: User = Depends(admin), db: Session = Depends(get_db)):
    ws = db.get(WorkspaceSettings, 1)
    if not ws.ai_enabled or not ws.semantic_enabled:
        raise HTTPException(409, "Enable AI and semantic search first.")
    ids = list(db.scalars(select(Candidate.id).where(Candidate.archived_at.is_(None)).order_by(Candidate.id).limit(10001)))
    if len(ids) > 10000:
        raise HTTPException(400, "For more than 10,000 profiles use the CLI reindex command.")
    queued = 0
    for cid in ids:
        key = f"embed:{cid}"
        old = db.scalar(select(WorkItem).where(WorkItem.dedupe_key == key))
        if old and old.status in {"queued", "running"}:
            continue
        if old:
            old.status, old.attempts, old.available_at = "queued", 0, utcnow()
        else:
            db.add(WorkItem(kind="embed_candidate", payload={"candidate_id": cid}, dedupe_key=key))
        queued += 1
    audit(db, user.id, "workspace.reindex_requested", "workspace", 1, {"count": queued})
    db.commit()
    return {"queued": queued}

@router.get("/audit")
def audit_events(page: int = Query(default=1, ge=1), action: str = Query(default="", max_length=80),
                 user: User = Depends(admin), db: Session = Depends(get_db)):
    q = select(AuditEvent)
    if action:
        q = q.where(AuditEvent.action == action)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(AuditEvent.id.desc()).offset((page - 1) * 50).limit(50))
    return {"total": total, "page": page, "items": [{"id": e.id, "action": e.action,
            "actor": e.actor.full_name if e.actor else "System", "entity_type": e.entity_type,
            "entity_id": e.entity_id, "detail": e.detail, "created_at": e.created_at} for e in rows]}

@router.get("/archives")
def archives(user: User = Depends(admin), db: Session = Depends(get_db)):
    return [{"id": c.id, "code": c.code, "full_name": c.full_name, "archived_at": c.archived_at} for c in db.scalars(select(Candidate).where(Candidate.archived_at.is_not(None)).order_by(Candidate.archived_at.desc()).limit(200))]

class SkillIn(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    aliases: list[str] = Field(default_factory=list, max_length=30)

@router.post('/skills')
def save_skill(data: SkillIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    from ..models import Skill
    from ..services.candidates import normalize_skill
    canonical = normalize_skill(data.name)
    aliases = list(dict.fromkeys(normalize_skill(a) for a in data.aliases))
    if any(not a or len(a)>100 for a in aliases):
        raise HTTPException(422, 'Aliases must contain 1-100 characters.')
    skill = db.scalar(select(Skill).where(Skill.normalized == canonical))
    wanted = set([canonical, *aliases])
    for other in db.scalars(select(Skill)):
        if skill and other.id == skill.id:
            continue
        if wanted & set([other.normalized, *other.aliases]):
            raise HTTPException(409, 'A name or alias already belongs to another canonical skill.')
    if skill is None:
        skill = Skill(name=data.name, normalized=canonical); db.add(skill)
    skill.aliases = aliases
    db.flush()
    audit(db, user.id, 'skill.updated', 'skill', skill.id)
    db.commit()
    return {'id': skill.id}
