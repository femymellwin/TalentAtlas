"""Bounded document intake with immutable bytes, quarantine and worker parsing."""
from datetime import date
import hashlib
import io
from pathlib import PurePosixPath
import re
import socket
import struct
import subprocess
import sys
import tempfile
import zipfile
from sqlalchemy import select, func, update
from ..config import settings, ROOT
from ..db import utcnow
from ..models import Candidate, Resume, Source, WorkItem
from ..security import audit
from .candidates import rebuild_document

MIMES = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "doc": "application/msword", "txt": "text/plain"}

def safe_filename(name):
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()[:240]
    if not name or "." not in name:
        raise ValueError("A filename with a supported extension is required.")
    return name

def inspect_archive(data, max_entries=1000, max_uncompressed=200 * 1024 * 1024, unique_basenames=True):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("The ZIP container is not valid.") from exc
    entries, total, names = z.infolist(), 0, set()
    if len(entries) > max_entries:
        raise ValueError("Archive contains too many entries.")
    for item in entries:
        path = PurePosixPath(item.filename.replace("\\", "/"))
        if path.is_absolute() or ".." in path.parts or any(":" in part for part in path.parts):
            raise ValueError("Unsafe path in archive.")
        if ((item.external_attr >> 16) & 0o170000) == 0o120000 or item.flag_bits & 1:
            raise ValueError("Symlinks and encrypted archive entries are not supported.")
        if item.is_dir():
            continue
        total += item.file_size
        if total > max_uncompressed or item.file_size > 50 * 1024 * 1024:
            raise ValueError("The expanded archive exceeds the safety limit.")
        if item.file_size > 1024 * 1024 and item.file_size / max(item.compress_size, 1) > 150:
            raise ValueError("Suspicious archive compression ratio.")
        if unique_basenames and path.name.casefold() in names:
            raise ValueError("Archive has duplicate basenames; rename the files before importing.")
        names.add(path.name.casefold())
    return z

def validate_file(filename, data):
    filename = safe_filename(filename)
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext not in MIMES:
        raise ValueError("Supported files: PDF, DOCX, DOC and UTF-8 TXT.")
    if not data or len(data) > settings.upload_limit:
        raise ValueError("Each document must contain data and be no larger than 10 MiB.")
    if ext == "pdf" and not data.startswith(b"%PDF-"):
        raise ValueError("The file is not a valid PDF container.")
    if ext == "doc" and not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ValueError("The file is not a legacy Word document.")
    if ext == "docx":
        with inspect_archive(data, 1500, 50 * 1024 * 1024, unique_basenames=False) as z:
            names = z.namelist()
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                raise ValueError("The DOCX package is missing its document.")
            if any("vbaProject" in name for name in names):
                raise ValueError("Macro-enabled documents are not accepted.")
    if ext == "txt":
        try:
            decoded = data.decode("utf-8-sig")
            if "\x00" in decoded:
                raise ValueError("Text files may not contain NUL bytes.")
        except UnicodeDecodeError as exc:
            raise ValueError("Text files must be UTF-8 encoded.") from exc
    return filename, MIMES[ext]

def store_resume(db, candidate_id, filename, data, actor_id, *, document_type="resume", document_date=None,
                 source_id=None, source_detail="", referral_name="", referral_email="", referral_phone="", make_primary=True):
    filename, mime = validate_file(filename, data)
    if document_type not in {"resume", "cv", "portfolio", "cover_letter", "other"}:
        raise ValueError("Invalid document type.")
    if document_date and document_date > utcnow().date():
        raise ValueError("The document's updated date cannot be in the future.")
    c = db.scalar(select(Candidate).where(Candidate.id == candidate_id, Candidate.archived_at.is_(None)).with_for_update())
    if not c:
        raise ValueError("Candidate not found or archived.")
    if source_id is None:
        source_id = c.source_id
        source_detail = source_detail or c.source_detail
        referral_name = referral_name or c.referred_by_name
        referral_email = referral_email or c.referred_by_email
        referral_phone = referral_phone or c.referred_by_phone
    if source_id:
        source = db.get(Source, source_id)
        if not source or not source.active:
            raise ValueError("Select an active source.")
        if source.is_referral and (not referral_name or not (referral_email or referral_phone)):
            raise ValueError("A referral name and email or phone are required for this document.")
    sha = hashlib.sha256(data).hexdigest()
    old = db.scalar(select(Resume).where(Resume.candidate_id == candidate_id, Resume.sha256 == sha))
    if old:
        return old, False
    version = (db.scalar(select(func.max(Resume.version)).where(Resume.candidate_id == candidate_id)) or 0) + 1
    make_primary = make_primary or version == 1
    if make_primary:
        db.execute(update(Resume).where(Resume.candidate_id == candidate_id).values(is_primary=False))
    r = Resume(candidate_id=candidate_id, version=version, filename=filename, blob=data, content_type=mime,
               size_bytes=len(data), sha256=sha, document_type=document_type, document_date=document_date,
               source_id=source_id or c.source_id, source_detail=source_detail,
               referral_name=referral_name, referral_email=referral_email, referral_phone=referral_phone,
               uploaded_by_id=actor_id, is_primary=make_primary)
    db.add(r)
    db.flush()
    c.latest_resume_at = r.created_at
    if document_type in {"resume", "cv"} and document_date and (not c.resume_updated_date or document_date > c.resume_updated_date):
        c.resume_updated_date = document_date
    c.row_version += 1
    c.updated_at = utcnow()
    db.add(WorkItem(kind="parse_resume", payload={"resume_id": r.id}, dedupe_key=f"parse:{r.id}"))
    rebuild_document(db, c)
    audit(db, actor_id, "resume.uploaded", "resume", r.id, {"candidate_id": c.id, "version": version, "bytes": len(data)})
    return r, True

def scan_bytes(data):
    if not settings.scan_required:
        return "not_required"
    # Fail closed: the caller leaves the file quarantined on any scanner failure.
    with socket.create_connection((settings.clamav_host, settings.clamav_port), timeout=15) as s:
        s.sendall(b"zINSTREAM\x00")
        for start in range(0, len(data), 65536):
            chunk = data[start:start + 65536]
            s.sendall(struct.pack("!I", len(chunk)) + chunk)
        s.sendall(struct.pack("!I", 0))
        result = b""
        while not result.endswith(b"\x00") and len(result) < 4096:
            chunk = s.recv(4096)
            if not chunk:
                break
            result += chunk
    if b"FOUND" in result:
        return "infected"
    if b"OK" not in result:
        raise RuntimeError("Malware scanner unavailable or unable to verify the file.")
    return "clean"

def extract_isolated(data, ext):
    # Only bounded, validated bytes reach the subprocess. No OCR is invoked.
    with tempfile.TemporaryDirectory(prefix="atlas-parse-") as directory:
        from pathlib import Path
        path = Path(directory) / ("input." + ext)
        path.write_bytes(data)
        proc = subprocess.run([sys.executable, "-m", "app.services.parse_document", str(path)],
                              capture_output=True, timeout=65, check=False, cwd=ROOT)
        if proc.returncode:
            raise ValueError("Document parsing failed. The original is retained for manual review.")
        return proc.stdout.decode("utf-8", errors="replace")[:100000]
