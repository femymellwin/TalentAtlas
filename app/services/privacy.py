"""Explicit archived-profile erasure. Backups and external exports are outside this transaction."""
import csv, io
from sqlalchemy import select, delete
from ..models import Candidate, Resume, WorkItem, ImportBatch, ImportRow, LegacyMapping
from ..security import audit

def purge_candidate(db, candidate_id):
    candidate = db.scalar(select(Candidate).where(Candidate.id == candidate_id).with_for_update())
    if not candidate or not candidate.archived_at:
        raise ValueError('Only an existing archived candidate may be purged.')
    if db.scalar(select(WorkItem.id).where(WorkItem.status == 'running').limit(1)):
        raise ValueError('Stop the workers and wait for running work to finish before erasing a profile.')
    resume_ids = set(db.scalars(select(Resume.id).where(Resume.candidate_id == candidate_id)))
    batch_ids = set(db.scalars(select(ImportRow.batch_id).where(ImportRow.candidate_id == candidate_id)))
    # Draft previews may not yet have resolved a candidate ID. Remove a whole matching raw
    # batch rather than claiming to erase one person's bytes from a shared CSV/ZIP archive.
    identifiers = {str(v).strip().casefold() for v in [candidate.email, candidate.phone, candidate.full_name] if v}
    for batch in db.scalars(select(ImportBatch).where(ImportBatch.csv_blob.is_not(None))):
        try:
            rows = csv.DictReader(io.StringIO(bytes(batch.csv_blob).decode('utf-8-sig')))
            if any(any(str(v).strip().casefold() in identifiers for v in row.values() if isinstance(v,str)) for row in rows):
                batch_ids.add(batch.id)
        except (UnicodeError, csv.Error):
            raise ValueError('An import payload could not be inspected. Review/clear that payload before erasure.')
    for item in list(db.scalars(select(WorkItem))):
        p = item.payload
        if p.get('candidate_id') == candidate_id or p.get('resume_id') in resume_ids or p.get('batch_id') in batch_ids:
            db.delete(item)
    for batch_id in batch_ids:
        batch = db.get(ImportBatch, batch_id)
        batch.csv_blob = batch.zip_blob = None
        batch.filename = 'erased-import.csv'
        batch.status, batch.message = 'cancelled_for_erasure', 'Retained input removed during an explicit privacy erasure; upload a new batch to retry.'
        for row in db.scalars(select(ImportRow).where(ImportRow.batch_id == batch_id)):
            row.message = 'Input erased by an administrator.'
    db.execute(delete(LegacyMapping).where(LegacyMapping.entity == 'candidate', LegacyMapping.new_id == candidate_id))
    audit(db, None, 'candidate.host_purged', 'candidate', candidate_id, {'resume_versions':len(resume_ids),'import_payloads_removed':len(batch_ids)})
    db.flush()
    db.execute(delete(Candidate).where(Candidate.id == candidate_id))
    return {'candidate_id':candidate_id,'resume_versions_removed':len(resume_ids),'import_payloads_removed':len(batch_ids)}
