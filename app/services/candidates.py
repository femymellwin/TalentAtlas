from datetime import timedelta
import hashlib
from fastapi import HTTPException
from sqlalchemy import select, func, delete
from sqlalchemy.orm import joinedload
from ..db import utcnow
from ..models import (Candidate, Skill, Country, Region, City, Source, User, Resume,
                      WorkspaceSettings, CandidateEmbedding, WorkItem)
from ..schemas import CandidateIn
from ..security import audit

def normalize_skill(value):
    return " ".join(value.casefold().strip().split())

def resolve_skills(db, names):
    result = []
    known = list(db.scalars(select(Skill)))
    lookup = {}
    for skill in known:
        for name in [skill.name, skill.normalized, *skill.aliases]:
            lookup[normalize_skill(name)] = skill
    for name in names:
        key = normalize_skill(name)
        if key in lookup:
            skill = lookup[key]
        else:
            skill = Skill(name=name.strip(), normalized=key)
            db.add(skill)
            db.flush()
            lookup[key] = skill
        if skill not in result:
            result.append(skill)
    return result

def get_candidate(db, cid, include_archived=False):
    q = select(Candidate).options(joinedload(Candidate.city), joinedload(Candidate.source), joinedload(Candidate.owner)).where(Candidate.id == cid)
    if not include_archived:
        q = q.where(Candidate.archived_at.is_(None))
    c = db.scalar(q)
    if not c:
        raise HTTPException(404, "Candidate not found.")
    return c

def validate_references(db, data: CandidateIn):
    if data.country_code and not db.get(Country, data.country_code):
        raise ValueError("Select a valid country.")
    if data.region_id:
        r = db.get(Region, data.region_id)
        if not r or r.country_code != data.country_code:
            raise ValueError("The state/region does not belong to the selected country.")
    if data.city_id:
        city = db.get(City, data.city_id)
        if not city or city.country_code != data.country_code or (data.region_id and city.region_id != data.region_id):
            raise ValueError("The city does not belong to the selected country/state.")
    if data.owner_id:
        owner = db.get(User, data.owner_id)
        if not owner or not owner.active or owner.role not in {"admin", "recruiter"}:
            raise ValueError("Assign an active recruiter or administrator.")
    if data.source_id:
        source = db.get(Source, data.source_id)
        if not source or not source.active:
            raise ValueError("Select an active source.")
        if source.is_referral and (not data.referred_by_name or not (data.referred_by_email or data.referred_by_phone)):
            raise ValueError("Referral sources require a referrer's name and email or phone.")
    cities = list(db.scalars(select(City).where(City.id.in_(set(data.preferred_city_ids))))) if data.preferred_city_ids else []
    if len(cities) != len(set(data.preferred_city_ids)):
        raise ValueError("A preferred location no longer exists.")
    return cities

def rebuild_document(db, c):
    resumes = db.scalars(select(Resume).where(Resume.candidate_id == c.id, Resume.parse_status == "ready", Resume.is_primary.is_(True)))
    text = " ".join([r.parsed_text[:100000] for r in resumes])
    c.search_document = "\n".join([c.full_name, c.headline, c.current_title, c.current_company,
                                    " ".join(s.name for s in c.skills), (c.legacy_details or {}).get("skills_text", "") or "", c.summary, c.education, text])[:180000]
    # A changed source invalidates the vector. Semantic results never use stale vectors.
    db.execute(delete(CandidateEmbedding).where(CandidateEmbedding.candidate_id == c.id))
    ws = db.get(WorkspaceSettings, 1)
    if ws and ws.ai_enabled and ws.semantic_enabled and not c.archived_at:
        # A new content hash gets a new task even when an older embedding is still running.
        digest = hashlib.sha256(c.search_document.encode()).hexdigest()
        key = f"embed:{c.id}:{digest}"
        item = db.scalar(select(WorkItem).where(WorkItem.dedupe_key == key).with_for_update())
        if item is None:
            db.add(WorkItem(kind="embed_candidate", payload={"candidate_id": c.id}, dedupe_key=key))
        elif item.status not in {"queued", "running"}:
            item.status, item.attempts, item.error, item.available_at = "queued", 0, "", utcnow()

def save_candidate(db, data: CandidateIn, actor, existing=None):
    preferred = validate_references(db, data)
    # Legacy duplicates are retained. Serialize new identity claims without requiring
    # a destructive unique constraint over historical data.
    if data.email and db.bind.dialect.name in {"mysql", "postgresql"}:
        from ..models import CandidateEmailLock
        key = hashlib.sha256(data.email.casefold().encode()).hexdigest()
        if db.bind.dialect.name == "mysql":
            from sqlalchemy.dialects.mysql import insert
            stmt = insert(CandidateEmailLock).values(key=key)
            stmt = stmt.on_duplicate_key_update(key=stmt.inserted.key)
        else:
            from sqlalchemy.dialects.postgresql import insert
            stmt = insert(CandidateEmailLock).values(key=key).on_conflict_do_nothing(index_elements=["key"])
        db.execute(stmt)
        db.scalar(select(CandidateEmailLock).where(CandidateEmailLock.key == key).with_for_update())
    duplicate = db.scalar(select(Candidate).where(Candidate.email == data.email, Candidate.id != (existing.id if existing else -1))) if data.email else None
    if duplicate and (not existing or data.email != existing.email):
        raise HTTPException(409, {"message": "This email already belongs to a candidate; review rather than merge automatically.", "candidate_id": duplicate.id})
    if existing:
        c = db.scalar(select(Candidate).where(Candidate.id == existing.id).with_for_update().execution_options(populate_existing=True))
        if data.row_version is None or data.row_version != c.row_version:
            raise HTTPException(409, "This profile changed in another session. Reload it before saving.")
        c.row_version += 1
        action = "candidate.updated"
    else:
        c = Candidate(created_by_id=actor.id)
        db.add(c)
        action = "candidate.created"
    fields = data.model_dump(exclude={"skills", "preferred_city_ids", "row_version"})
    for k, v in fields.items():
        setattr(c, k, v)
    if not c.owner_id:
        c.owner_id = actor.id
    if c.city_id and not c.region_id:
        c.region_id = db.get(City, c.city_id).region_id
    if c.consent_status == "consented" and not c.consent_recorded_at:
        c.consent_recorded_at = utcnow()
    ws = db.get(WorkspaceSettings, 1)
    if not c.retention_until:
        c.retention_until = (utcnow() + timedelta(days=ws.retention_days if ws else 730)).date()
    c.skills = resolve_skills(db, data.skills)
    c.preferred_cities = preferred
    db.flush()
    rebuild_document(db, c)
    audit(db, actor.id, action, "candidate", c.id, {"fields": sorted(fields.keys())})
    return c

def completeness(c):
    present = [bool(c.email or c.phone), bool(c.headline), c.experience_years is not None,
               bool(c.city_id or c.location_note), bool(c.skills), bool(c.source_id),
               c.notice_days is not None, bool(c.latest_resume_at), bool(c.current_title),
               c.consent_status != "unrecorded"]
    return round(sum(present) / len(present) * 100)

def serialize(c, detail=False):
    d = {"id": c.id, "code": c.legacy_code or c.code, "full_name": c.full_name, "email": c.email,
         "phone": c.phone, "headline": c.headline, "current_title": c.current_title,
         "current_company": c.current_company, "experience_years": c.experience_years,
         "country_code": c.country_code, "region_id": c.region_id, "city_id": c.city_id,
         "city": c.city.name if c.city else c.location_note, "status": c.status,
         "skills": [s.name for s in c.skills], "source": c.source.name if c.source else "Unspecified",
         "source_id": c.source_id, "notice_days": c.notice_days, "work_mode": c.work_mode,
         "available_from": c.available_from, "owner": c.owner.full_name if c.owner else "Unassigned",
         "owner_id": c.owner_id, "created_at": c.created_at, "updated_at": c.updated_at,
         "latest_resume_at": c.latest_resume_at, "resume_updated_date": c.resume_updated_date,
         "row_version": c.row_version, "completeness": completeness(c), "archived_at": c.archived_at}
    if detail:
        d["legacy_details"] = c.legacy_details or {}
        for key in CandidateIn.model_fields:
            if hasattr(c, key) and key != "skills":
                d[key] = getattr(c, key)
        d["preferred_city_ids"] = [x.id for x in c.preferred_cities]
        d["preferred_cities"] = [{"id": x.id, "name": x.name, "country_code": x.country_code} for x in c.preferred_cities]
        d["consent_recorded_at"] = c.consent_recorded_at
        d["retention_until"] = c.retention_until
    return d
