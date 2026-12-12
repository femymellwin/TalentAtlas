"""Durable PostgreSQL worker: SKIP LOCKED, leases, bounded retries, no Redis."""
from datetime import timedelta
import logging
import os
import signal
import socket
import time
import uuid
from sqlalchemy import select, update, or_
from .config import settings
from .db import SessionLocal, utcnow
from .models import WorkItem, Resume, Candidate, WorkerHeartbeat, ImportBatch
from .services.documents import scan_bytes, extract_isolated
from .services.candidates import rebuild_document
from .services.ai import summarize_resume, update_embedding
from .security import audit

log = logging.getLogger("atlas.worker")
WORKER_ID = socket.gethostname() + "-" + uuid.uuid4().hex[:10]
STOP = False

def heartbeat(item_id=None):
    with SessionLocal() as db:
        beat = db.get(WorkerHeartbeat, WORKER_ID)
        if not beat:
            beat = WorkerHeartbeat(id=WORKER_ID)
            db.add(beat)
        beat.last_seen = utcnow()
        if item_id:
            db.execute(update(WorkItem).where(WorkItem.id == item_id, WorkItem.locked_by == WORKER_ID).values(locked_at=utcnow()))
        db.commit()

def claim():
    with SessionLocal() as db:
        now = utcnow()
        db.execute(update(WorkItem).where(WorkItem.status == "running", WorkItem.locked_at < now - timedelta(minutes=10)).values(status="queued", locked_by=None))
        db.execute(update(WorkItem).where(WorkItem.status == "queued", WorkItem.attempts >= 4).values(status="failed", error="Worker lease expired after the final attempt; an administrator may retry."))
        q = select(WorkItem).where(WorkItem.status == "queued", WorkItem.available_at <= now, WorkItem.attempts < 4).order_by(WorkItem.id).with_for_update(skip_locked=db.bind.dialect.name != "mysql").limit(1)
        item = db.scalar(q)
        if not item:
            db.commit()
            return None
        item.status, item.locked_at, item.locked_by = "running", now, WORKER_ID
        item.attempts += 1
        db.commit()
        return item.id, item.kind, item.payload

def perform(item_id, kind, payload):
    if kind == "import_csv":
        from .services.imports import process_import
        process_import(payload["batch_id"], heartbeat=lambda: heartbeat(item_id))
        return
    with SessionLocal() as db:
        if kind in {"parse_resume", "summarize_resume"}:
            r = db.get(Resume, payload["resume_id"])
            if not r:
                return
            c = db.get(Candidate, r.candidate_id)
            if not c or c.archived_at:
                return
            if kind == "summarize_resume":
                summarize_resume(db, r)
                audit(db, None, "resume.ai_summary_generated", "resume", r.id)
                db.commit()
                return
            data = bytes(r.blob)
            result = scan_bytes(data)
            r.scan_status = result
            if result == "infected":
                r.parse_status, r.parse_message = "blocked", "Malware detected. This file cannot be downloaded or indexed."
                r.parsed_text, r.ai_summary = "", {}
                db.flush()
                db.refresh(c, with_for_update=True)
                rebuild_document(db, c)
                db.commit()
                return
            ext = r.filename.rsplit(".", 1)[-1].lower()
            r.parse_status, r.parse_message = "processing", ""
            db.commit()
            if ext == "doc":
                r.parse_status, r.parse_message = "unsupported", "Original DOC preserved. Convert to DOCX or a text PDF for extraction."
                db.commit()
                return
            text_value = extract_isolated(data, ext)
            r.parsed_text, r.parsed_at = text_value, utcnow()
            r.parse_status = "ready" if text_value.strip() else "needs_ocr"
            r.parse_message = "" if text_value.strip() else "No text layer found. OCR is not included; upload a searchable PDF or enter details manually."
            db.flush()
            db.refresh(c, with_for_update=True)
            rebuild_document(db, c)
            audit(db, None, "resume.parsed", "resume", r.id, {"status": r.parse_status})
            db.commit()
        elif kind == "embed_candidate":
            c = db.get(Candidate, payload["candidate_id"])
            if c and not c.archived_at:
                update_embedding(db, c)
                db.commit()
        else:
            raise ValueError("Unknown worker task type.")

def run_once():
    heartbeat()
    claimed = claim()
    if not claimed:
        return False
    item_id, kind, payload = claimed
    error = None
    try:
        perform(item_id, kind, payload)
    except Exception as exc:
        log.error("Task %s (%s) failed: %s", item_id, kind, type(exc).__name__)
        error = str(exc)[:500] if isinstance(exc, (ValueError, RuntimeError, TimeoutError)) else "Worker operation failed; inspect protected service logs and retry."
    with SessionLocal() as db:
        item = db.scalar(select(WorkItem).where(WorkItem.id == item_id, WorkItem.locked_by == WORKER_ID).with_for_update())
        if not item:
            return True
        item.error = error or ""
        item.status = ("failed" if item.attempts >= 4 else "queued") if error else "done"
        item.available_at = utcnow() + timedelta(seconds=min(300, 15 * 2 ** item.attempts))
        item.locked_by, item.locked_at = None, None
        if error and item.status == "failed":
            if kind == "parse_resume":
                r = db.get(Resume, payload["resume_id"])
                if r:
                    r.parse_status, r.parse_message = "failed", "Processing failed after retries. An administrator can retry this file."
            if kind == "import_csv":
                b = db.get(ImportBatch, payload["batch_id"])
                if b:
                    b.status, b.message = "failed", "Import worker failed. Review the service health and retry."
        db.commit()
    return True

def stop(signum, frame):
    global STOP
    STOP = True

if __name__ == "__main__":
    settings.validate()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not STOP:
        try:
            if not run_once():
                time.sleep(3)
        except Exception:
            log.exception("Worker loop failed")
            time.sleep(5)
