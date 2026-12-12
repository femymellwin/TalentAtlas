"""Bound-parameter search. AI can propose filters, never SQL or permissions."""
from datetime import datetime, time, timedelta, timezone
import re
from sqlalchemy import select, func, or_, and_, not_, text, exists
from sqlalchemy.orm import joinedload
from ..db import utcnow
from ..models import Candidate, CandidateSkill, Skill, Resume, PoolMember, CandidateLocation, WorkspaceSettings
from ..schemas import SearchFilters
from .candidates import normalize_skill

def escaped(value):
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

def contains(column, value):
    return column.ilike("%" + escaped(value) + "%", escape="\\")

def at_start(d):
    return datetime.combine(d, time.min, tzinfo=timezone.utc)

def _sqlite_keywords(q):
    # Test-only portable equivalent for websearch phrases, OR and -excluded words.
    tokens = re.findall(r'-?"[^"\n]+"|\S+', q)
    groups, current = [], []
    for token in tokens:
        if token.upper() == "OR":
            if current:
                groups.append(and_(*current)); current = []
            continue
        if token.upper() == "AND":
            continue
        neg = token.startswith("-")
        word = token.lstrip("-").strip('"')
        if not word:
            continue
        term = contains(Candidate.search_document, word)
        current.append(not_(term) if neg else term)
    if current:
        groups.append(and_(*current))
    return or_(*groups) if groups else Candidate.id < 0

def build_query(db, f: SearchFilters):
    c = Candidate
    q = select(c).where(c.archived_at.is_(None))
    rank = None
    if f.q:
        if db.bind.dialect.name == "postgresql":
            match = text("candidates.search_vector @@ websearch_to_tsquery('simple', :search_q)")
            q = q.where(or_(match, contains(c.email, f.q), contains(c.phone, f.q))).params(search_q=f.q)
            rank = text("ts_rank_cd(candidates.search_vector, websearch_to_tsquery('simple', :search_q)) DESC")
        else:
            q = q.where(or_(_sqlite_keywords(f.q), contains(c.email, f.q), contains(c.phone, f.q)))
    if f.skills:
        # Canonical aliases are resolved in Python, predicates remain exact relational membership.
        known = list(db.scalars(select(Skill)))
        lookup = {normalize_skill(n): s.id for s in known for n in [s.name, s.normalized, *s.aliases]}
        groups = []
        for name in f.skills:
            sid = lookup.get(normalize_skill(name), -1)
            groups.append(exists(select(CandidateSkill.candidate_id).where(CandidateSkill.candidate_id == c.id, CandidateSkill.skill_id == sid)))
        q = q.where(and_(*groups) if f.skill_mode == "all" else or_(*groups))
    for field, value in [("headline", f.headline), ("current_company", f.company), ("education", f.education), ("languages", f.language)]:
        if value:
            q = q.where(contains(getattr(c, field), value))
    exact = {"country_code": f.country_code, "region_id": f.region_id, "city_id": f.city_id,
             "status": f.status, "source_id": f.source_id, "owner_id": f.owner_id,
             "work_mode": f.work_mode, "employment_type": f.employment_type,
             "consent_status": f.consent_status, "currency": f.currency, "salary_period": f.salary_period,
             "willing_to_relocate": f.relocation}
    for field, value in exact.items():
        if value is not None:
            q = q.where(getattr(c, field) == value)
    for field, minimum, maximum in [(c.experience_years, f.experience_min, f.experience_max),
                                    (c.expected_salary, f.expected_salary_min, f.expected_salary_max)]:
        if minimum is not None:
            q = q.where(field >= minimum)
        if maximum is not None:
            q = q.where(field <= maximum)
    if f.notice_max is not None:
        q = q.where(c.notice_days <= f.notice_max)  # Unknown is not immediate availability.
    if f.available_before:
        q = q.where(c.available_from <= f.available_before)
    if f.referral:
        q = q.where(or_(contains(c.referred_by_name, f.referral), contains(c.referred_by_email, f.referral), contains(c.referred_by_phone, f.referral)))
    if f.preferred_city_id:
        q = q.where(exists(select(CandidateLocation.candidate_id).where(CandidateLocation.candidate_id == c.id, CandidateLocation.city_id == f.preferred_city_id)))
    if f.pool_id:
        q = q.where(exists(select(PoolMember.candidate_id).where(PoolMember.candidate_id == c.id, PoolMember.pool_id == f.pool_id)))
    for column, start, end in [(c.created_at, f.created_from, f.created_to),
                               (c.updated_at, f.updated_from, None),
                               (c.latest_resume_at, f.resume_uploaded_from, f.resume_uploaded_to)]:
        if start:
            q = q.where(column >= at_start(start))
        if end:
            q = q.where(column < at_start(end + timedelta(days=1)))
    if f.resume_updated_from:
        q = q.where(c.resume_updated_date >= f.resume_updated_from)
    if f.has_resume is not None:
        pred = exists(select(Resume.id).where(Resume.candidate_id == c.id))
        q = q.where(pred if f.has_resume else not_(pred))
    if f.document_type or f.file_type:
        r = select(Resume.id).where(Resume.candidate_id == c.id)
        if f.document_type:
            r = r.where(Resume.document_type == f.document_type)
        if f.file_type:
            r = r.where(Resume.filename.ilike("%." + f.file_type))
        q = q.where(exists(r))
    if f.resume_versions_min:
        count = select(func.count(Resume.id)).where(Resume.candidate_id == c.id).correlate(c).scalar_subquery()
        q = q.where(count >= f.resume_versions_min)
    if f.freshness:
        ws = db.get(WorkspaceSettings, 1)
        cutoff = utcnow().date() - timedelta(days=ws.stale_days if ws else 90)
        if f.freshness == "fresh":
            q = q.where(c.resume_updated_date >= cutoff)
        elif f.freshness == "stale":
            q = q.where(c.resume_updated_date < cutoff)
        else:
            q = q.where(c.resume_updated_date.is_(None))
    order = {"updated": c.updated_at.desc(), "created": c.created_at.desc(),
             "experience_asc": (c.experience_years.is_(None), c.experience_years.asc()),
             "experience_desc": (c.experience_years.is_(None), c.experience_years.desc()), "name": c.full_name.asc(),
             "relevance": rank if rank is not None else c.updated_at.desc()}
    selected = order[f.sort]
    return q.order_by(*(selected if isinstance(selected, tuple) else (selected,)), c.id.desc())

def search_candidates(db, filters):
    q = build_query(db, filters)
    count = db.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    rows = db.scalars(q.options(joinedload(Candidate.city), joinedload(Candidate.source), joinedload(Candidate.owner))
                       .offset((filters.page - 1) * filters.page_size).limit(filters.page_size)).all()
    return rows, count
