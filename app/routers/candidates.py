import csv
import io
import json
import time
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File, Form, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, update, delete
from sqlalchemy.orm import Session
from pydantic import ValidationError
from ..db import get_db, utcnow
from ..models import (Candidate, Resume, User, Note, Reminder, Application, WorkItem,
                      AuditEvent, SearchEvent, CandidateEmbedding)
from ..schemas import CandidateIn, SearchFilters, NoteIn, StrictModel
from ..security import current_user, writer, admin, audit
from ..services.candidates import get_candidate, save_candidate, serialize, rebuild_document
from ..services.search import search_candidates, build_query
from ..services.documents import store_resume

router = APIRouter(prefix="/api", tags=["Candidates"])

def query_filters(request):
    data = {k: v for k, v in request.query_params.items() if v != ""}
    if "skills" in data:
        data["skills"] = [s.strip() for s in data["skills"].split(",") if s.strip()]
    return SearchFilters(**data)

@router.get("/candidates")
def candidates(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    start = time.perf_counter()
    filters = query_filters(request)
    rows, total = search_candidates(db, filters)
    duration = (time.perf_counter() - start) * 1000
    db.add(SearchEvent(actor_id=user.id, filter_keys=[k for k, v in filters.model_dump().items() if v not in (None, "", [], False) and k not in {"page", "page_size", "sort"}],
                       result_count=total, duration_ms=duration))
    db.commit()
    return {"items": [serialize(c) for c in rows], "total": total, "page": filters.page, "page_size": filters.page_size, "duration_ms": round(duration, 1)}

@router.post("/candidates", status_code=201)
def create_candidate(data: CandidateIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    c = save_candidate(db, data, user)
    db.commit()
    return serialize(c, True)

@router.get("/candidates/export")
def export_candidates(request: Request, user: User = Depends(writer), db: Session = Depends(get_db)):
    f = query_filters(request)
    q = build_query(db, f)
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    if total > 10000:
        raise HTTPException(400, "Narrow the search to 10,000 candidates or fewer before exporting.")
    fields = ["code", "full_name", "email", "phone", "headline", "current_title", "current_company", "experience_years",
              "country_code", "city", "skills", "source", "notice_days", "status", "created_at", "latest_resume_at", "resume_updated_date"]
    output = io.StringIO()
    w = csv.DictWriter(output, fieldnames=fields)
    w.writeheader()
    for c in db.scalars(q):
        row = serialize(c)
        row["skills"] = " | ".join(row["skills"])
        w.writerow({k: safe_csv(row.get(k)) for k in fields})
    audit(db, user.id, "candidates.exported", "export", detail={"count": total})
    db.commit()
    return Response(output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="talent-atlas-candidates.csv"', "Cache-Control": "no-store"})

def safe_csv(value):
    value = "" if value is None else str(value)
    if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value

@router.get("/candidates/{cid}")
def candidate_detail(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = get_candidate(db, cid)
    detail = serialize(c, True)
    detail["resumes"] = [resume_json(r) for r in db.scalars(select(Resume).where(Resume.candidate_id == cid).order_by(Resume.version.desc()))]
    detail["notes"] = [{"id": n.id, "kind": n.kind, "body": n.body, "created_at": n.created_at,
                        "author": n.author.full_name if n.author else "Imported"} for n in db.scalars(select(Note).where(Note.candidate_id == cid).order_by(Note.created_at.desc()).limit(100))]
    detail["reminders"] = [{"id": r.id, "title": r.title, "due_at": r.due_at, "completed_at": r.completed_at, "assigned_to_id": r.assigned_to_id} for r in db.scalars(select(Reminder).where(Reminder.candidate_id == cid).order_by(Reminder.due_at).limit(100))]
    detail["applications"] = [{"id": a.id, "job_title": a.job.title, "client": a.job.client, "stage": a.stage, "updated_at": a.updated_at} for a in db.scalars(select(Application).where(Application.candidate_id == cid).order_by(Application.updated_at.desc()))]
    detail["activity"] = [{"action": e.action, "at": e.created_at, "actor": e.actor.full_name if e.actor else "System"} for e in db.scalars(select(AuditEvent).where(AuditEvent.entity_type == "candidate", AuditEvent.entity_id == str(cid)).order_by(AuditEvent.created_at.desc()).limit(30))]
    return detail

@router.put("/candidates/{cid}")
def edit_candidate(cid: int, data: CandidateIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    c = save_candidate(db, data, user, get_candidate(db, cid))
    db.commit()
    return serialize(c, True)

@router.post("/candidates/{cid}/archive")
def archive_candidate(cid: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    c = get_candidate(db, cid)
    c.archived_at = utcnow()
    c.row_version += 1
    audit(db, user.id, "candidate.archived", "candidate", cid)
    db.commit()
    return {"ok": True}

@router.post("/candidates/{cid}/restore")
def restore_candidate(cid: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    c = get_candidate(db, cid, True)
    was_archived = c.archived_at is not None
    c.archived_at = None
    c.row_version += 1
    if was_archived:
        # Archived imports are deliberately not processed by the worker. Restore
        # must requeue pending files so their quarantine can clear after scanning.
        for resume in db.scalars(select(Resume).where(Resume.candidate_id == cid, Resume.scan_status == "pending")):
            db.add(WorkItem(kind="parse_resume", payload={"resume_id": resume.id},
                            dedupe_key=f"restore-parse:{resume.id}:{c.row_version}"))
    audit(db, user.id, "candidate.restored", "candidate", cid)
    db.commit()
    return {"ok": True}

@router.post("/candidates/{cid}/notes")
def add_note(cid: int, data: NoteIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    c = get_candidate(db, cid)
    db.add(Note(candidate_id=cid, author_id=user.id, kind=data.kind, body=data.body))
    if data.kind in {"call", "email"}:
        c.last_contacted_at = utcnow()
    audit(db, user.id, "candidate.note_added", "candidate", cid, {"kind": data.kind})
    db.commit()
    return {"ok": True}

def resume_json(r):
    return {"id": r.id, "version": r.version, "filename": r.filename, "content_type": r.content_type,
            "size_bytes": r.size_bytes, "sha256": r.sha256, "document_type": r.document_type,
            "document_date": r.document_date, "uploaded_at": r.created_at,
            "source": r.source.name if r.source else "Unspecified", "source_detail": r.source_detail,
            "referral_name": r.referral_name, "referral_email": r.referral_email, "referral_phone": r.referral_phone,
            "uploaded_by": r.uploaded_by.full_name if r.uploaded_by else "Imported", "is_primary": r.is_primary,
            "scan_status": r.scan_status, "parse_status": r.parse_status, "parse_message": r.parse_message,
            "ai_summary": r.ai_summary, "parsed_at": r.parsed_at}

@router.post("/candidates/{cid}/resumes", status_code=201)
def upload_resume(cid: int, file: UploadFile = File(...), document_type: str = Form("resume"),
                        document_date: str = Form(""), source_id: str = Form(""), source_detail: str = Form(""),
                        referral_name: str = Form(""), referral_email: str = Form(""), referral_phone: str = Form(""),
                        make_primary: bool = Form(True), user: User = Depends(writer), db: Session = Depends(get_db)):
    from ..config import settings
    from ..schemas import normalize_email, normalize_phone
    data = file.file.read(settings.upload_limit + 1)
    get_candidate(db, cid)
    if any(len(x) > limit for x, limit in [(source_detail, 500), (referral_name, 160), (referral_email, 254), (referral_phone, 40)]):
        raise HTTPException(422, "Source/referral metadata is too long.")
    r, created = store_resume(db, cid, file.filename or "", data, user.id,
                             document_type=document_type, document_date=date.fromisoformat(document_date) if document_date else None,
                             source_id=int(source_id) if source_id else None, source_detail=source_detail,
                             referral_name=referral_name, referral_email=normalize_email(referral_email) or "",
                             referral_phone=normalize_phone(referral_phone), make_primary=make_primary)
    db.commit()
    return {"resume": resume_json(r), "created": created, "message": "Uploaded and queued for scanning/extraction." if created else "Identical file already exists for this candidate; no duplicate version was created."}

@router.get("/resumes/{rid}/download")
def download_resume(rid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    from ..config import settings
    from urllib.parse import quote
    r = db.get(Resume, rid)
    if not r:
        raise HTTPException(404, "Resume not found.")
    get_candidate(db, r.candidate_id)
    allowed = {"clean"} if settings.scan_required else {"clean", "not_required"}
    if r.scan_status not in allowed:
        raise HTTPException(423, "This document is quarantined until malware scanning succeeds.")
    content = bytes(r.blob)
    audit(db, user.id, "resume.downloaded", "resume", rid, {"candidate_id": r.candidate_id})
    db.commit()
    return Response(content, media_type="application/octet-stream", headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(r.filename),
                                                                            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@router.get("/resumes/{rid}/text")
def resume_text(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(Resume, rid)
    if not r:
        raise HTTPException(404, "Resume not found.")
    get_candidate(db, r.candidate_id)
    return {"text": r.parsed_text if r.parse_status == "ready" else "", "status": r.parse_status, "message": r.parse_message}

@router.post("/resumes/{rid}/primary")
def set_primary(rid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    r = db.get(Resume, rid)
    if not r:
        raise HTTPException(404, "Resume not found.")
    get_candidate(db, r.candidate_id)
    c = db.scalar(select(Candidate).where(Candidate.id == r.candidate_id).with_for_update())
    db.execute(update(Resume).where(Resume.candidate_id == c.id).values(is_primary=False))
    r.is_primary = True
    db.flush()
    rebuild_document(db, c)
    c.row_version += 1
    audit(db, user.id, "resume.primary_changed", "candidate", c.id, {"resume_id": rid})
    db.commit()
    return {"ok": True}

@router.post("/resumes/{rid}/summarize")
def summarize(rid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    from ..models import WorkspaceSettings
    ws = db.get(WorkspaceSettings, 1)
    if not ws or not ws.ai_enabled:
        raise HTTPException(409, "Enable local AI in administration first.")
    r = db.get(Resume, rid)
    if not r:
        raise HTTPException(404, "Resume not found.")
    get_candidate(db, r.candidate_id)
    if r.parse_status != "ready":
        raise HTTPException(409, "Text extraction must complete first.")
    key = f"summary:{rid}"
    item = db.scalar(select(WorkItem).where(WorkItem.dedupe_key == key))
    if item and item.status in {"queued", "running"}:
        return {"ok": True, "queued": True}
    if item:
        item.status, item.attempts, item.available_at = "queued", 0, utcnow()
    else:
        db.add(WorkItem(kind="summarize_resume", payload={"resume_id": rid}, dedupe_key=key))
    audit(db, user.id, "resume.summary_requested", "resume", rid)
    db.commit()
    return {"ok": True, "queued": True}
