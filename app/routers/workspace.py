from datetime import timedelta
import io
import csv
import time
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File, Form, Response
from sqlalchemy import select, func, or_, delete, update
from sqlalchemy.orm import Session
from ..db import get_db, utcnow
from ..models import (User, Country, Region, City, Source, Skill, WorkspaceSettings, Reminder, Pool, PoolMember,
                      SavedSearch, Job, Application, ApplicationEvent, Candidate, ImportBatch, ImportRow,
                      WorkItem, SearchEvent)
from ..schemas import (ReminderIn, PoolIn, MemberIn, SavedSearchIn, JobIn, ApplicationIn, StageIn,
                       AIRequest, SearchFilters)
from ..security import current_user, writer, admin, audit, throttle
from ..services.search import contains, search_candidates
from ..services.candidates import get_candidate, serialize, normalize_skill
from ..services.analytics import analytics
from ..services.ai import plan_search, semantic_search, AIUnavailable
from ..services.imports import read_rows, HEADERS
from ..services.documents import inspect_archive

router = APIRouter(prefix="/api", tags=["Workspace"])

@router.get("/reference")
def reference(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ws = db.get(WorkspaceSettings, 1)
    return {"countries": [{"code": c.code, "name": c.name} for c in db.scalars(select(Country).order_by(Country.name))],
            "sources": [{"id": s.id, "name": s.name, "is_referral": s.is_referral} for s in db.scalars(select(Source).where(Source.active.is_(True)).order_by(Source.name))],
            "owners": [{"id": u.id, "name": u.full_name} for u in db.scalars(select(User).where(User.active.is_(True), User.role.in_(["admin", "recruiter"])).order_by(User.full_name))],
            "skills": [{"id": s.id, "name": s.name} for s in db.scalars(select(Skill).order_by(Skill.name).limit(3000))],
            "settings": {"brand_name": ws.brand_name, "organization": ws.organization, "ai_enabled": ws.ai_enabled,
                         "semantic_enabled": ws.semantic_enabled, "stale_days": ws.stale_days, "geo_manifest": ws.geo_manifest} if ws else {}}

@router.get("/locations/regions")
def regions(country_code: str = Query(min_length=2, max_length=2), user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": r.id, "name": r.name, "code": r.code} for r in db.scalars(select(Region).where(Region.country_code == country_code).order_by(Region.name))]

@router.get("/locations/cities")
def cities(country_code: str | None = Query(default=None, min_length=2, max_length=2),
           region_id: int | None = Query(default=None, gt=0), q: str = Query(default="", max_length=100),
           ids: str = Query(default="", max_length=500), user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = select(City)
    if country_code:
        query = query.where(City.country_code == country_code)
    if region_id:
        query = query.where(City.region_id == region_id)
    if ids:
        try:
            values = [int(v) for v in ids.split(",")][:30]
        except ValueError as exc:
            raise HTTPException(422, "Invalid city identifiers.") from exc
        query = query.where(City.id.in_(values))
    elif q:
        query = query.where(or_(contains(City.name, q), contains(City.aliases, q)))
    else:
        return []
    rows = db.scalars(query.order_by(City.name).limit(30)).all()
    return [{"id": c.id, "name": c.name, "country_code": c.country_code, "region_id": c.region_id,
             "region": c.region.name if c.region else "", "label": ", ".join(filter(None, [c.name, c.region.name if c.region else "", c.country_code]))} for c in rows]

@router.get("/analytics")
def dashboard_analytics(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return analytics(db)

@router.get("/reminders")
def reminders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Reminder).join(Candidate).where(Candidate.archived_at.is_(None))
    if user.role != "admin":
        q = q.where(Reminder.assigned_to_id == user.id)
    return [{"id": r.id, "candidate_id": r.candidate_id, "candidate": r.candidate.full_name,
             "title": r.title, "due_at": r.due_at, "completed_at": r.completed_at,
             "assignee": r.assignee.full_name} for r in db.scalars(q.order_by(Reminder.completed_at.is_not(None), Reminder.due_at).limit(300))]

@router.post("/reminders", status_code=201)
def reminder_create(data: ReminderIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    get_candidate(db, data.candidate_id)
    assigned = data.assigned_to_id or user.id
    owner = db.get(User, assigned)
    if not owner or not owner.active or owner.role not in {"admin", "recruiter"}:
        raise HTTPException(422, "Select an active recruiter.")
    r = Reminder(**data.model_dump(exclude={"assigned_to_id"}), assigned_to_id=assigned)
    db.add(r)
    audit(db, user.id, "candidate.reminder_created", "candidate", data.candidate_id)
    db.commit()
    return {"id": r.id}

@router.post("/reminders/{rid}/complete")
def reminder_complete(rid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    r = db.get(Reminder, rid)
    if not r:
        raise HTTPException(404, "Reminder not found.")
    if r.assigned_to_id != user.id and user.role != "admin":
        raise HTTPException(403, "Only the assigned recruiter or an administrator can complete this reminder.")
    r.completed_at = utcnow()
    audit(db, user.id, "candidate.reminder_completed", "candidate", r.candidate_id)
    db.commit()
    return {"ok": True}

@router.get("/pools")
def pools(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": p.id, "name": p.name, "description": p.description,
             "count": sum(c.archived_at is None for c in p.members), "created_at": p.created_at} for p in db.scalars(select(Pool).order_by(Pool.name))]

@router.post("/pools", status_code=201)
def pool_create(data: PoolIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    p = Pool(**data.model_dump(), created_by_id=user.id)
    db.add(p)
    db.flush()
    audit(db, user.id, "pool.created", "pool", p.id)
    db.commit()
    return {"id": p.id}

@router.post("/pools/{pid}/members")
def pool_members(pid: int, data: MemberIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    p = db.get(Pool, pid)
    if not p:
        raise HTTPException(404, "Talent pool not found.")
    ids = set(data.candidate_ids)
    candidates = list(db.scalars(select(Candidate).where(Candidate.id.in_(ids), Candidate.archived_at.is_(None))))
    if len(candidates) != len(ids):
        raise HTTPException(422, "A selected candidate does not exist or is archived.")
    for c in candidates:
        if not db.get(PoolMember, (pid, c.id)):
            db.add(PoolMember(pool_id=pid, candidate_id=c.id))
    audit(db, user.id, "pool.members_added", "pool", pid, {"count": len(ids)})
    db.commit()
    return {"ok": True}

@router.delete("/pools/{pid}/members/{cid}")
def pool_remove(pid: int, cid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    db.execute(delete(PoolMember).where(PoolMember.pool_id == pid, PoolMember.candidate_id == cid))
    audit(db, user.id, "pool.member_removed", "pool", pid, {"candidate_id": cid})
    db.commit()
    return {"ok": True}

@router.get("/saved-searches")
def saved_searches(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": s.id, "name": s.name, "filters": s.filters, "shared": s.shared,
             "owner_id": s.owner_id} for s in db.scalars(select(SavedSearch).where(or_(SavedSearch.owner_id == user.id, SavedSearch.shared.is_(True))).order_by(SavedSearch.name))]

@router.post("/saved-searches", status_code=201)
def save_search(data: SavedSearchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if data.shared and user.role == "viewer":
        raise HTTPException(403, "Reviewers may save private searches only.")
    s = SavedSearch(owner_id=user.id, name=data.name, filters=data.filters.model_dump(mode="json"), shared=data.shared)
    db.add(s)
    db.commit()
    return {"id": s.id}

@router.delete("/saved-searches/{sid}")
def remove_saved(sid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(SavedSearch, sid)
    if not s:
        raise HTTPException(404, "Saved search not found.")
    if s.owner_id != user.id and user.role != "admin":
        raise HTTPException(403, "Only the owner or an administrator can delete this saved search.")
    db.delete(s)
    db.commit()
    return {"ok": True}

@router.post("/ai/interpret")
def ai_interpret(data: AIRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    throttle(db, "ai_interpret", str(user.id), 30, 300)
    f, plan, method, warnings = plan_search(db, data.prompt, data.use_ai)
    audit(db, user.id, "search.interpreted", "search", detail={"method": method})
    db.commit()
    return {"filters": f.model_dump(mode="json"), "interpreted": plan.model_dump(mode="json"),
            "method": method, "warnings": warnings, "requires_review": True}

@router.post("/ai/semantic")
def ai_semantic(data: AIRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    throttle(db, "ai_semantic", str(user.id), 20, 300)
    f, plan, method, warnings = plan_search(db, data.prompt, False if data.reviewed_filters is not None else data.use_ai)
    if data.reviewed_filters is not None:
        f = data.reviewed_filters
    result = semantic_search(db, data.prompt, f)
    items = []
    for row in result:
        c = get_candidate(db, row["candidate_id"])
        items.append({**serialize(c), "cosine_distance": row["cosine_distance"]})
    audit(db, user.id, "search.semantic", "search", detail={"results": len(items)})
    db.commit()
    return {"items": items, "filters": f.model_dump(mode="json"), "warnings": warnings,
            "note": "Only indexed candidates are included. Cosine distance is not a qualification score or hiring recommendation."}

@router.get("/jobs")
def jobs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Application.job_id, func.count()).group_by(Application.job_id)).all())
    return [{"id": j.id, "title": j.title, "client": j.client, "description": j.description,
             "required_skills": j.required_skills, "experience_min": j.experience_min,
             "experience_max": j.experience_max, "city": j.city.name if j.city else "Any location",
             "city_id": j.city_id, "status": j.status, "applications": counts.get(j.id, 0), "created_at": j.created_at} for j in db.scalars(select(Job).order_by(Job.created_at.desc()).limit(300))]

@router.post("/jobs", status_code=201)
def job_create(data: JobIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    if data.city_id and not db.get(City, data.city_id):
        raise HTTPException(422, "Select a valid city.")
    j = Job(**data.model_dump(), owner_id=user.id)
    db.add(j)
    db.flush()
    audit(db, user.id, "job.created", "job", j.id)
    db.commit()
    return {"id": j.id}

@router.put("/jobs/{jid}")
def job_edit(jid: int, data: JobIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found.")
    if data.city_id and not db.get(City, data.city_id):
        raise HTTPException(422, "Invalid city.")
    for key, value in data.model_dump().items():
        setattr(j, key, value)
    audit(db, user.id, "job.updated", "job", jid)
    db.commit()
    return {"ok": True}

@router.get("/jobs/{jid}/matches")
def job_matches(jid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise HTTPException(404, "Job not found.")
    filters = SearchFilters(skills=j.required_skills, skill_mode="any", experience_min=j.experience_min,
                            experience_max=j.experience_max, city_id=j.city_id, page_size=100)
    rows, total = search_candidates(db, filters)
    required = {normalize_skill(s) for s in j.required_skills}
    values = []
    for c in rows:
        have = {normalize_skill(n) for s in c.skills for n in [s.name, *s.aliases]}
        matched = [s for s in j.required_skills if normalize_skill(s) in have]
        values.append({**serialize(c), "matched_skills": matched, "required_count": len(required),
                       "missing_skills": [s for s in j.required_skills if normalize_skill(s) not in have]})
    values.sort(key=lambda c: -len(c["matched_skills"]))
    return {"items": values, "total": total, "limit": 100, "note": "Rule-based evidence comparison of up to 100 recent filtered profiles. Not an exhaustive ranked hiring recommendation."}

@router.get("/applications")
def applications(job_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Application).join(Candidate).where(Candidate.archived_at.is_(None))
    if job_id:
        q = q.where(Application.job_id == job_id)
    return [{"id": a.id, "candidate_id": a.candidate_id, "candidate": a.candidate.full_name,
             "headline": a.candidate.headline, "job_id": a.job_id, "job_title": a.job.title,
             "client": a.job.client, "stage": a.stage, "note": a.note, "updated_at": a.updated_at} for a in db.scalars(q.order_by(Application.updated_at.desc()).limit(500))]

@router.post("/applications", status_code=201)
def application_create(data: ApplicationIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    get_candidate(db, data.candidate_id)
    job = db.get(Job, data.job_id)
    if not job or job.status != "open":
        raise HTTPException(422, "Select an open job.")
    a = Application(**data.model_dump(), created_by_id=user.id)
    db.add(a)
    db.flush()
    db.add(ApplicationEvent(application_id=a.id, stage=a.stage, actor_id=user.id))
    audit(db, user.id, "candidate.submitted", "candidate", data.candidate_id, {"job_id": data.job_id})
    db.commit()
    return {"id": a.id}

@router.put("/applications/{aid}/stage")
def stage_update(aid: int, data: StageIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    a = db.scalar(select(Application).where(Application.id == aid).with_for_update())
    if not a:
        raise HTTPException(404, "Application not found.")
    get_candidate(db, a.candidate_id)
    if a.stage != data.stage:
        db.add(ApplicationEvent(application_id=aid, stage=data.stage, actor_id=user.id))
    a.stage = data.stage
    if data.note is not None:
        a.note = data.note
    audit(db, user.id, "candidate.application_stage_changed", "candidate", a.candidate_id, {"job_id": a.job_id, "stage": data.stage})
    db.commit()
    return {"ok": True}

@router.get("/imports/template")
def import_template(user: User = Depends(writer)):
    out = io.StringIO()
    csv.writer(out).writerow(HEADERS)
    return Response(out.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="candidate-import-template.csv"'})

@router.get("/imports")
def imports_list(user: User = Depends(writer), db: Session = Depends(get_db)):
    q = select(ImportBatch)
    if user.role != "admin":
        q = q.where(ImportBatch.created_by_id == user.id)
    return [batch_json(b) for b in db.scalars(q.order_by(ImportBatch.created_at.desc()).limit(50))]

def batch_json(b):
    return {"id": b.id, "filename": b.filename, "status": b.status, "dry_run": b.dry_run,
            "total": b.total, "succeeded": b.succeeded, "failed": b.failed, "message": b.message,
            "created_at": b.created_at, "mode": b.mode}

@router.post("/imports", status_code=202)
def import_preview(csv_file: UploadFile = File(...), zip_file: UploadFile | None = File(default=None),
                         mode: str = Form("create"), user: User = Depends(writer), db: Session = Depends(get_db)):
    if mode not in {"create", "upsert"}:
        raise HTTPException(422, "Mode must be create or upsert.")
    data = csv_file.file.read(5 * 1024 * 1024 + 1)
    read_rows(data)
    archive = zip_file.file.read(50 * 1024 * 1024 + 1) if zip_file and zip_file.filename else None
    if archive:
        if len(archive) > 50 * 1024 * 1024:
            raise HTTPException(413, "ZIP files are limited to 50 MiB.")
        with inspect_archive(archive):
            pass
    b = ImportBatch(created_by_id=user.id, filename=(csv_file.filename or "import.csv")[:255],
                    csv_blob=data, zip_blob=archive, mode=mode, dry_run=True)
    db.add(b)
    db.flush()
    db.add(WorkItem(kind="import_csv", payload={"batch_id": b.id}, dedupe_key=f"preview:{b.id}"))
    audit(db, user.id, "import.preview_requested", "import", b.id)
    db.commit()
    return batch_json(b)

def get_batch(db, bid, user):
    b = db.get(ImportBatch, bid)
    if not b:
        raise HTTPException(404, "Import not found.")
    if b.created_by_id != user.id and user.role != "admin":
        raise HTTPException(403, "This import belongs to another user.")
    return b

@router.get("/imports/{bid}")
def import_detail(bid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    b = get_batch(db, bid, user)
    return {**batch_json(b), "rows": [{"line": r.line_number, "status": r.status, "message": r.message, "candidate_id": r.candidate_id} for r in db.scalars(select(ImportRow).where(ImportRow.batch_id == bid).order_by(ImportRow.line_number))]}

@router.post("/imports/{bid}/commit")
def import_commit(bid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    b = get_batch(db, bid, user)
    b = db.scalar(select(ImportBatch).where(ImportBatch.id == bid).with_for_update())
    if b.status != "preview_ready" or not b.dry_run:
        raise HTTPException(409, "A completed preview is required before importing.")
    if b.failed:
        raise HTTPException(409, "Correct the preview errors and upload a new CSV before committing.")
    b.dry_run, b.status = False, "queued"
    db.add(WorkItem(kind="import_csv", payload={"batch_id": bid}, dedupe_key=f"apply:{bid}"))
    audit(db, user.id, "import.committed", "import", bid)
    db.commit()
    return {"ok": True}
