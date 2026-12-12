"""Preview-first CSV/ZIP import, per-row transactions, explicit identity resolution."""
import csv
import json
import io
from datetime import date
from pathlib import PurePosixPath
from pydantic import ValidationError
from sqlalchemy import select, or_, func
from ..db import SessionLocal
from ..models import ImportBatch, ImportRow, Candidate, City, Country, Source, User, WorkspaceSettings
from ..schemas import CandidateIn, normalize_email, normalize_phone
from .candidates import save_candidate, validate_references
from .documents import inspect_archive, store_resume, validate_file

ALIASES = {"country": "country_code", "city": "current_city", "total_experience_years": "experience_years", "notice_period_days": "notice_days",
           "summary_text": "summary", "skills_text": "skills", "current_ctc": "current_salary",
           "expected_ctc": "expected_salary", "resume_file": "resume_filename", "current_location": "current_city",
           "status_code": "status", "status_name": "status"}
HEADERS = ["full_name", "email", "phone", "headline", "current_title", "current_company", "experience_years",
           "country_code", "state", "current_city", "preferred_locations", "skills", "notice_days", "available_from",
           "status", "source", "source_detail", "referred_by_name", "referred_by_email", "referred_by_phone",
           "current_salary", "expected_salary", "currency", "salary_period", "work_mode", "employment_type",
           "education", "languages", "summary", "consent_status", "resume_filename", "resume_updated_date", "document_type"]


def read_rows(data):
    if len(data) > 5 * 1024 * 1024:
        raise ValueError("CSV files are limited to 5 MiB.")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Save the CSV as UTF-8.") from exc
    csv.field_size_limit(100000)
    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        raise ValueError("CSV is empty.")
    headers = [ALIASES.get(h.strip().lower().replace(" ", "_"), h.strip().lower().replace(" ", "_")) for h in reader.fieldnames]
    if "full_name" not in headers or len(headers) != len(set(headers)):
        raise ValueError("CSV must include full_name and must not contain duplicate headers after normalization.")
    allowed = set(HEADERS) | set(CandidateIn.model_fields) | {"status_id", "current_location_id", "legacy_code"}
    unknown = set(headers) - allowed
    if unknown:
        raise ValueError("Unrecognized CSV columns: " + ", ".join(sorted(unknown)))
    result = []
    for number, row in enumerate(reader, start=2):
        if len(result) >= 1000:
            raise ValueError("One import supports at most 1,000 candidates. Split larger files into batches.")
        if None in row:
            raise ValueError(f"Line {number}: unexpected columns; quote fields containing commas.")
        values = {headers[i]: (row.get(key) or "").strip() for i, key in enumerate(reader.fieldnames)}
        if any(values.values()):
            result.append((number, values))
    if not result:
        raise ValueError("CSV has no data rows.")
    return result


def resolve_city(db, name, country=None, state=None):
    if not name:
        return None
    from .search import contains
    q = select(City).where(or_(func.lower(City.name) == name.casefold(), contains(City.aliases, name)))
    if country:
        q = q.where(City.country_code == country)
    rows = [c for c in db.scalars(q.limit(201)) if name.casefold() in [c.name.casefold(), *c.aliases.casefold().split("|")]]
    if state:
        rows = [c for c in rows if c.region and (c.region.name.casefold() == state.casefold() or c.region.code.casefold() == state.casefold())]
    if len(rows) != 1:
        raise ValueError(f"City '{name[:100]}' is unknown or ambiguous. Supply country_code and state, or add the location first.")
    return rows[0]


def identity_match(db, row):
    email = normalize_email(row.get("email"))
    phone = normalize_phone(row.get("phone"))
    conditions = []
    if email:
        conditions.append(Candidate.email == email)
    if phone:
        conditions.append(Candidate.phone == phone)
    matches = list(db.scalars(select(Candidate).where(or_(*conditions)))) if conditions else []
    if len(matches) > 1:
        raise ValueError("Email/phone resolves to multiple profiles. Review the conflict manually; no automatic merge was made.")
    if matches and matches[0].archived_at:
        raise ValueError("Identity belongs to an archived profile. An administrator must review or restore it.")
    return matches[0] if matches else None


def row_to_schema(db, row, existing=None):
    if row.get("status_id") and not row.get("status"):
        raise ValueError("Resolve legacy status_id to a textual status before importing.")
    if row.get("current_location_id") and not row.get("current_city"):
        raise ValueError("Resolve legacy current_location_id to country/state/city names before importing.")
    fields = {}
    if existing:
        from .candidates import serialize
        detail = serialize(existing, detail=True)
        fields = {k: v for k, v in detail.items() if k in CandidateIn.model_fields}
    for key in CandidateIn.model_fields:
        if key in {"skills", "preferred_city_ids", "row_version"}:
            continue
        if row.get(key, "") != "":
            fields[key] = row[key]
    if row.get("preferred_city_ids"):
        fields["preferred_city_ids"] = json.loads(row["preferred_city_ids"])
    if row.get("skills"):
        fields["skills"] = [s.strip() for s in row["skills"].replace("|", ",").split(",") if s.strip()]
    country = row.get("country_code", "").upper() or fields.get("country_code")
    if country and len(country) != 2:
        match = db.scalar(select(Country).where(Country.name.ilike(country)))
        if not match:
            raise ValueError("Unknown country; use an ISO2 code or a country name from master data.")
        country = match.code
        fields["country_code"] = country
    if row.get("current_city"):
        city = resolve_city(db, row["current_city"], country, row.get("state"))
        fields.update(city_id=city.id, region_id=city.region_id, country_code=city.country_code)
    elif country:
        fields["country_code"] = country
    if row.get("preferred_locations"):
        cities = []
        for spec in row["preferred_locations"].replace(",", "|").split("|"):
            if not spec.strip():
                continue
            place_country, place_name = country, spec.strip()
            if ":" in place_name:
                place_country, place_name = place_name.split(":", 1)
                place_country = place_country.strip().upper()
            cities.append(resolve_city(db, place_name.strip(), place_country))
        fields["preferred_city_ids"] = [c.id for c in cities]
    if row.get("source"):
        source = db.scalar(select(Source).where(Source.name.ilike(row["source"]), Source.active.is_(True)))
        if not source:
            raise ValueError("Unknown source; add it in administration before importing.")
        fields["source_id"] = source.id
    if existing:
        fields["row_version"] = existing.row_version
    schema = CandidateIn(**fields)
    validate_references(db, schema)
    return schema


def _public_error(exc):
    if isinstance(exc, ValidationError):
        return "; ".join(".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors())[:600]
    if isinstance(exc, ValueError):
        return str(exc)[:600]
    from fastapi import HTTPException
    if isinstance(exc, HTTPException):
        return str(exc.detail)[:600]
    return "This row failed validation or conflicted with an existing record; no partial candidate changes were committed."


def process_import(batch_id, heartbeat=None):
    with SessionLocal() as db:
        batch = db.get(ImportBatch, batch_id)
        if not batch or not batch.csv_blob:
            raise ValueError("The import payload is unavailable.")
        rows = read_rows(batch.csv_blob)
        z = inspect_archive(batch.zip_blob) if batch.zip_blob else None
        files = {PurePosixPath(i.filename.replace("\\", "/")).name.casefold(): i for i in z.infolist() if not i.is_dir()} if z else {}
        batch.status, batch.total, batch.message = "running", len(rows), ""
        db.commit()
        dry_run, mode, actor_id = batch.dry_run, batch.mode, batch.created_by_id
    try:
        for number, row in rows:
            if heartbeat:
                heartbeat()
            with SessionLocal() as db:
                existing_line = db.scalar(select(ImportRow).where(ImportRow.batch_id == batch_id, ImportRow.line_number == number))
                if existing_line and existing_line.status in {"created", "updated", "skipped"} and not dry_run:
                    continue  # Retry-safe after worker restarts.
                try:
                    candidate = identity_match(db, row)
                    schema = row_to_schema(db, row, candidate if mode == "upsert" else None)
                    filedata, filename = None, row.get("resume_filename", "")
                    if filename:
                        if filename.replace("\\", "/") != PurePosixPath(filename.replace("\\", "/")).name:
                            raise ValueError("resume_filename must be a basename, not a path.")
                        if not z or filename.casefold() not in files:
                            raise ValueError("The referenced resume file is missing from the ZIP.")
                        filedata = z.read(files[filename.casefold()])
                        validate_file(filename, filedata)
                    docdate = date.fromisoformat(row["resume_updated_date"]) if row.get("resume_updated_date") else None
                    if docdate and not filename:
                        raise ValueError("A document updated date requires resume_filename and its file in the ZIP.")
                    if docdate and docdate > date.today():
                        raise ValueError("resume_updated_date cannot be in the future.")
                    doctype = row.get("document_type") or "resume"
                    if doctype not in {"resume", "cv", "portfolio", "cover_letter", "other"}:
                        raise ValueError("Invalid document_type.")
                    status, message, cid = "valid", "Ready to import", None
                    if candidate and mode == "create":
                        status, message, cid = "skipped", "Existing identity; create-only mode does not modify it.", candidate.id
                    elif dry_run:
                        message = "Will update existing profile" if candidate else "Will create a new profile"
                    else:
                        actor = db.get(User, actor_id)
                        if not actor or not actor.active or actor.role not in {"admin", "recruiter"}:
                            raise ValueError("The importing user is no longer authorized.")
                        c = save_candidate(db, schema, actor, existing=candidate if mode == "upsert" else None)
                        cid = c.id
                        if filedata:
                            store_resume(db, cid, filename, filedata, actor_id, document_date=docdate,
                                         document_type=doctype, source_id=schema.source_id, source_detail=schema.source_detail,
                                         referral_name=schema.referred_by_name, referral_email=schema.referred_by_email, referral_phone=schema.referred_by_phone)
                        status, message = ("updated" if candidate else "created"), "Committed"
                    if not existing_line:
                        existing_line = ImportRow(batch_id=batch_id, line_number=number)
                        db.add(existing_line)
                    existing_line.status, existing_line.message, existing_line.candidate_id = status, message, cid
                    db.commit()
                except Exception as exc:
                    db.rollback()
                    line = db.scalar(select(ImportRow).where(ImportRow.batch_id == batch_id, ImportRow.line_number == number))
                    if not line:
                        line = ImportRow(batch_id=batch_id, line_number=number)
                        db.add(line)
                    line.status, line.message = "error", _public_error(exc)
                    db.commit()
    finally:
        if z:
            z.close()
    with SessionLocal() as db:
        batch = db.get(ImportBatch, batch_id)
        statuses = list(db.scalars(select(ImportRow.status).where(ImportRow.batch_id == batch_id)))
        batch.failed = statuses.count("error")
        batch.succeeded = sum(s in {"valid", "created", "updated"} for s in statuses)
        batch.status = "preview_ready" if dry_run else "completed"
        batch.message = "Review errors before committing. Skipped rows do not modify records." if dry_run else "Import completed; each row has its own outcome."
        # Remove original bulk PII after an applied run. Per-candidate original files remain in resumes.
        if not dry_run:
            batch.csv_blob, batch.zip_blob = None, None
        db.commit()
