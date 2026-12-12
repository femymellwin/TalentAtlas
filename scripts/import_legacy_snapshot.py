"""One-time, fail-closed legacy import into an EMPTY TalentAtlas candidate/user database.
Reads an on-server consistent JSON export and original resume files; never writes to legacy.
Full source rows are retained in a private target archive for reconciliation, including deleted rows.
"""
import argparse, hashlib, json, re
from datetime import datetime, date, timezone
from pathlib import Path
from sqlalchemy import select, func, text
from app.db import SessionLocal, utcnow
from app.models import (User,Candidate,Resume,Note,Reminder,City,Country,LegacyMapping,
                        WorkItem,Source,WorkspaceSettings)
from app.cli import seed
from app.services.candidates import resolve_skills, rebuild_document

def dt(v):
    return datetime.fromisoformat(v).replace(tzinfo=timezone.utc) if v and not v.startswith('0000') else None

def num(v): return float(v) if v not in (None,'') else None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--resumes',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
    a=p.parse_args(); data=json.loads(a.snapshot.read_text()); report={'source_counts':{k:len(v) for k,v in data.items()},'file_hashes_verified':0,'deleted_resumes_archived':0,'duplicate_email_groups':0,'notes':[]}
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(Candidate)) or db.scalar(select(func.count()).select_from(User)):
            raise SystemExit('Refusing import: target candidate/user tables must be empty.')
        if data['clients'] or data['candidate_submissions']:raise SystemExit('Nonempty legacy submissions require explicit mapping; refusing incomplete import.')
        seed(db,'starter')
        db.execute(text('CREATE TABLE IF NOT EXISTS legacy_source_rows (source_table VARCHAR(80) NOT NULL, source_row INTEGER NOT NULL, payload JSON NOT NULL, PRIMARY KEY(source_table,source_row))'))
        for table,rows in data.items():
            for i,row in enumerate(rows):
                db.execute(text('INSERT INTO legacy_source_rows(source_table,source_row,payload) VALUES (:t,:i,:p)'),{'t':table,'i':i,'p':json.dumps(row)})
        users={}
        for u in data['users']:
            if not (u['password_hash'].startswith(('$2y$','$2b$','$2a$','$argon2'))):raise ValueError('Unsupported legacy password hash')
            uid=int(u['id']);users[uid]=uid
            db.add(User(id=uid,email=u['email'].strip().lower(),full_name=u['full_name'],password_hash=u['password_hash'],role=u['role'],active=bool(int(u['is_active'])),force_password_change=True,created_at=dt(u['created_at']) or utcnow(),updated_at=dt(u['updated_at']) or utcnow()))
            db.add(LegacyMapping(entity='user',old_id=str(uid),new_id=uid))
        db.flush(); locations={}
        for l in data['m_location']:
            country=(l.get('country') or '').strip();cc={'india':'IN','united arab emirates':'AE','uae':'AE','united states':'US'}.get(country.casefold())
            if country and not cc:report['notes'].append('Unmapped legacy country preserved in source archive')
            if not cc:cc='IN' if not country else None
            if not cc:continue
            city=db.scalar(select(City).where(City.country_code==cc,func.lower(City.name)==l['city'].casefold()).limit(1))
            if not city:city=City(country_code=cc,name=l['city'],aliases='');db.add(city);db.flush()
            locations[int(l['id'])]=city
        statuses={int(v['id']):v['code'] for v in data['m_status']}; source=db.scalar(select(Source).where(Source.name=='Legacy import'))
        by_id={};emails={}
        for c in data['candidates']:
            cid=int(c['id']);loc=locations.get(int(c['current_location_id'] or 0)); email=c['email'] or None
            if email:emails[email.casefold()]=emails.get(email.casefold(),0)+1
            obj=Candidate(id=cid,legacy_details={k:c.get(k) for k in ('current_ctc','expected_ctc','skills_text','last_submission_at','available_from')},legacy_code=c['candidate_code'],full_name=c['full_name'],email=email,phone=c['phone'] or '',headline=c['headline'] or '',current_title=c['current_title'] or '',current_company=c['current_company'] or '',experience_years=num(c['total_experience_years']),city_id=loc.id if loc else None,country_code=loc.country_code if loc else None,region_id=loc.region_id if loc else None,status=statuses[int(c['status_id'])],notice_days=int(c['notice_period_days']) if c['notice_period_days'] is not None else None,available_from=date.fromisoformat(c['available_from']) if c['available_from'] and not c['available_from'].startswith('0000') else None,summary=c['summary_text'] or '',source_id=source.id,created_by_id=int(c['created_by']),owner_id=int(c['created_by']),created_at=dt(c['created_at']) or utcnow(),updated_at=dt(c['updated_at']) or utcnow(),archived_at=(dt(c['updated_at']) or utcnow()) if int(c['is_deleted']) else None,last_contacted_at=dt(c['last_contacted_at']))
            # Salary units/currency were not declared by legacy; keep original numeric values in the source archive rather than inventing units.
            db.add(obj);db.flush();obj.skills=resolve_skills(db,[x.strip() for x in re.split('[,|;]',c['skills_text'] or '') if x.strip() and len(x.strip()) <= 100]);by_id[cid]=obj
            db.add(LegacyMapping(entity='candidate',old_id=str(cid),new_id=cid))
        db.flush()
        for row in data['candidate_preferred_locations']:
            city=locations.get(int(row['location_id']));c=by_id[int(row['candidate_id'])]
            if city and city not in c.preferred_cities:c.preferred_cities.append(city)
        versions={}; primary=set()
        for r in sorted(data['candidate_resumes'],key=lambda r:(int(r['candidate_id']),r['uploaded_at'],int(r['id']))):
            if int(r['is_deleted']):report['deleted_resumes_archived']+=1;continue
            if r['storage_driver']!='local':raise ValueError('Non-local resume requires explicit retrieval')
            base=a.resumes.resolve(); path=(base/r['storage_key']).resolve()
            if base not in path.parents:raise ValueError('Unsafe legacy storage path')
            raw=path.read_bytes(); digest=hashlib.sha256(raw).hexdigest()
            if digest!=r['sha256']:raise ValueError('Resume hash mismatch; import stopped')
            cid=int(r['candidate_id']);versions[cid]=versions.get(cid,0)+1;is_primary=bool(int(r['is_primary']))
            if is_primary and cid in primary:raise ValueError('Multiple primary resumes; manual review required')
            if is_primary:primary.add(cid)
            rid=int(r['id']);uploaded=dt(r['uploaded_at']) or utcnow()
            obj=Resume(id=rid,candidate_id=cid,version=versions[cid],filename=r['original_file_name'],content_type=r['mime_type'],size_bytes=len(raw),sha256=digest,blob=raw,uploaded_by_id=int(r['uploaded_by']),is_primary=is_primary,scan_status='pending',parse_status='queued',created_at=uploaded,updated_at=uploaded)
            db.add(obj);db.add(WorkItem(kind='parse_resume',payload={'resume_id':rid},dedupe_key='legacy-parse:'+str(rid)));db.add(LegacyMapping(entity='resume',old_id=str(rid),new_id=rid));report['file_hashes_verified']+=1
            c=by_id[cid];c.latest_resume_at=max(c.latest_resume_at or uploaded,uploaded)
        types={int(t['id']):t['name'] for t in data['m_note_type']}
        for n in data['candidate_notes']:
            db.add(Note(id=int(n['id']),candidate_id=int(n['candidate_id']),author_id=int(n['created_by']),kind='general',body='['+types[int(n['note_type_id'])]+'] '+n['note_text'],created_at=dt(n['created_at']) or utcnow(),updated_at=dt(n['created_at']) or utcnow()))
        for h in data['candidate_status_history']:
            db.add(Note(candidate_id=int(h['candidate_id']),author_id=int(h['changed_by']),kind='general',body='Legacy status change: '+statuses.get(int(h['old_status_id'] or 0),'unknown')+' -> '+statuses[int(h['new_status_id'])]+'. '+(h['note'] or ''),created_at=dt(h['changed_at']) or utcnow(),updated_at=dt(h['changed_at']) or utcnow()))
        for n in data['candidate_reminders']:
            db.add(Reminder(id=int(n['id']),candidate_id=int(n['candidate_id']),assigned_to_id=int(n['created_by']),title=n['message'][:300],due_at=dt(n['remind_at']),completed_at=dt(n['done_at']),created_at=dt(n['created_at']) or utcnow(),updated_at=dt(n['created_at']) or utcnow()))
        db.flush()
        for c in by_id.values():rebuild_document(db,c)
        report['duplicate_email_groups']=sum(v>1 for v in emails.values());report['notes']+=['Duplicate emails retained as separate candidate records; no automatic merges.','Original salary values, country/state strings, full reminder text, deleted resume metadata, statuses and all source fields retained in legacy_source_rows.','Evaluation snapshot only; reconcile legacy changes before cutover.']
        db.commit();report['target_counts']={m.__tablename__:db.scalar(select(func.count()).select_from(m)) for m in (User,Candidate,Resume,Note,Reminder)}
    a.report.write_text(json.dumps(report,indent=2));a.report.chmod(0o600);print(json.dumps(report,indent=2))
if __name__=='__main__':main()
