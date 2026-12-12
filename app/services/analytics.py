from datetime import timedelta
import statistics
from sqlalchemy import select, func, case, or_
from ..db import utcnow
from ..models import (Candidate, Resume, Source, City, Skill, CandidateSkill, User, Application,
                      ApplicationEvent, WorkItem, Reminder, SearchEvent, WorkspaceSettings)

def analytics(db):
    now = utcnow()
    cutoff = now - timedelta(days=30)
    ws = db.get(WorkspaceSettings, 1)
    fresh_cutoff = now.date() - timedelta(days=ws.stale_days if ws else 90)
    active = Candidate.archived_at.is_(None)
    count = lambda model, *clauses: db.scalar(select(func.count()).select_from(model).where(*clauses)) or 0
    total = count(Candidate, active)
    fresh = count(Candidate, active, Candidate.resume_updated_date >= fresh_cutoff)
    unknown = count(Candidate, active, Candidate.resume_updated_date.is_(None))
    distribution = lambda col: [{"label": label or "Unspecified", "count": n} for label, n in db.execute(select(col, func.count(Candidate.id)).where(active).group_by(col).order_by(func.count(Candidate.id).desc()))]
    sources = [{"label": name or "Unspecified", "count": n} for name, n in db.execute(select(Source.name, func.count(Candidate.id)).select_from(Candidate).outerjoin(Source).where(active).group_by(Source.name).order_by(func.count(Candidate.id).desc()))]
    cities = [{"label": name or "Not recorded", "count": n} for name, n in db.execute(select(City.name, func.count(Candidate.id)).select_from(Candidate).outerjoin(City, City.id == Candidate.city_id).where(active).group_by(City.name).order_by(func.count(Candidate.id).desc()).limit(12))]
    skills = [{"label": name, "count": n} for name, n in db.execute(select(Skill.name, func.count(CandidateSkill.candidate_id)).join(CandidateSkill).join(Candidate, Candidate.id == CandidateSkill.candidate_id).where(active).group_by(Skill.name).order_by(func.count(CandidateSkill.candidate_id).desc()).limit(12))]
    recruiter = [{"label": name or "Unassigned", "count": n} for name, n in db.execute(select(User.full_name, func.count(Candidate.id)).select_from(Candidate).outerjoin(User, Candidate.created_by_id == User.id).where(active, Candidate.created_at >= cutoff).group_by(User.full_name).order_by(func.count(Candidate.id).desc()))]
    exp = []
    for label, low, high in [("0-2 years", 0, 2), ("2-5 years", 2, 5), ("5-10 years", 5, 10), ("10+ years", 10, 71)]:
        exp.append({"label": label, "count": count(Candidate, active, Candidate.experience_years >= low, Candidate.experience_years < high)})
    exp.append({"label": "Not recorded", "count": count(Candidate, active, Candidate.experience_years.is_(None))})
    daily = dict(db.execute(select(func.date(Candidate.created_at), func.count(Candidate.id)).where(active, Candidate.created_at >= cutoff).group_by(func.date(Candidate.created_at))).all())
    trend = []
    for offset in range(29, -1, -1):
        d = (now - timedelta(days=offset)).date()
        trend.append({"date": d.isoformat(), "count": daily.get(d.isoformat(), daily.get(d, 0))})
    # Calculate a bounded recent-sample percentile; this is not an uncapped database percentile.
    searches = list(db.scalars(select(SearchEvent.duration_ms).where(SearchEvent.created_at >= cutoff).order_by(SearchEvent.id.desc()).limit(10000)))
    searches.sort()
    p95 = searches[min(len(searches) - 1, int((len(searches) - 1) * .95))] if searches else None
    resumes = count(Resume)
    quality = [
        {"label": "Missing contact details", "count": count(Candidate, active, Candidate.email.is_(None), Candidate.phone == "")},
        {"label": "No resume attached", "count": count(Candidate, active, Candidate.latest_resume_at.is_(None))},
        {"label": "Consent/basis not recorded", "count": count(Candidate, active, Candidate.consent_status == "unrecorded")},
        {"label": "Retention review due", "count": count(Candidate, active, Candidate.retention_until < now.date())},
        {"label": "Document date unknown", "count": unknown},
    ]
    stages = [{"label": s, "count": n} for s, n in db.execute(select(Application.stage, func.count(Application.id)).group_by(Application.stage))]
    return {"total_candidates": total, "total_resumes": resumes,
            "new_candidates_30d": count(Candidate, active, Candidate.created_at >= cutoff),
            "uploads_30d": count(Resume, Resume.created_at >= cutoff),
            "fresh_candidates": fresh, "fresh_percent": round(fresh * 100 / total, 1) if total else 0,
            "stale_candidates": count(Candidate, active, Candidate.resume_updated_date < fresh_cutoff),
            "unknown_document_date": unknown, "fresh_days": ws.stale_days if ws else 90,
            "open_reminders": count(Reminder, Reminder.completed_at.is_(None)),
            "overdue_reminders": count(Reminder, Reminder.completed_at.is_(None), Reminder.due_at <= now),
            "ready_resumes": count(Resume, Resume.parse_status == "ready"),
            "pending_jobs": count(WorkItem, WorkItem.status.in_(["queued", "running"])),
            "failed_jobs": count(WorkItem, WorkItem.status == "failed"),
            "database_document_bytes": db.scalar(select(func.coalesce(func.sum(Resume.size_bytes), 0))) or 0,
            "searches_30d": count(SearchEvent, SearchEvent.created_at >= cutoff),
            "search_p95_ms": round(p95, 2) if p95 is not None else None,
            "search_p95_sample_cap": 10000,
            "sources": sources, "locations": cities, "skills": skills, "recruiters": recruiter,
            "statuses": distribution(Candidate.status), "experience": exp, "trend": trend,
            "quality": quality, "pipeline": stages, "generated_at": now}
