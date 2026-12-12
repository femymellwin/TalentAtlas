import io, json, gzip, hashlib, subprocess, sys, importlib.util
from pathlib import Path
from datetime import timedelta
import pytest
from sqlalchemy import select, func
from app.models import User, Candidate, Resume, WorkItem, WorkspaceSettings, CandidateEmbedding, Region, City, Country, AuditEvent, ImportBatch
from app.db import utcnow
from app.security import totp_at, decrypt
from app.services import ai, geography
from app.services.candidates import rebuild_document
from app.services.privacy import purge_candidate
from app.services.documents import validate_file
from app.services.imports import row_to_schema
from conftest import create, PASSWORD

def test_mfa_enable_validates_password_and_code(logged,db):
    assert logged.post('/api/auth/mfa/start',json={'current_password':'wrong'}).status_code==400
    r=logged.post('/api/auth/mfa/start',json={'current_password':PASSWORD});assert r.status_code==200
    secret=r.json()['secret']
    assert logged.post('/api/auth/mfa/enable',json={'code':'nototp'}).status_code==400
    step=int(utcnow().timestamp())//30
    assert logged.post('/api/auth/mfa/enable',json={'code':totp_at(secret,step)}).status_code==200
    db.expire_all();u=db.get(User,1);assert u.mfa_secret!=secret and decrypt(u.mfa_secret)==secret
    assert logged.get('/api/me').json()['user']['mfa_enabled'] is True

def test_mfa_enable_without_setup(logged):
    assert logged.post('/api/auth/mfa/enable',json={'code':'123456'}).status_code==400

def test_login_rate_limit(client):
    import re
    token=re.search('name="csrf" value="([^"]+)"',client.get('/login').text).group(1)
    responses=[client.post('/api/auth/login',json={'email':'absent@example.test','password':'bad','csrf':token}).status_code for _ in range(11)]
    assert responses[:10]==[401]*10 and responses[10]==429

def test_session_is_not_plaintext_in_database(logged,db):
    from app.models import LoginSession
    token=logged.cookies.get('atlas_session'); session=db.scalar(select(LoginSession))
    assert token and session.token_hash!=token and len(session.token_hash)==64

def test_duplicate_region_names_require_code(logged,db):
    db.add_all([Region(country_code='US',name='Example Region',code='US-EX1'),Region(country_code='US',name='Example Region',code='US-EX2')]);db.commit()
    payload={'country_code':'US','region_name':'Example Region','city_name':'Example City'}
    assert logged.post('/api/admin/locations',json=payload).status_code==422
    payload['region_code']='US-EX2';assert logged.post('/api/admin/locations',json=payload).status_code==201

def test_starter_is_idempotent_and_keeps_iso_duplicate_names(db):
    geography.starter(db);db.commit()
    first=(db.scalar(select(func.count()).select_from(Country)),db.scalar(select(func.count()).select_from(Region)),db.scalar(select(func.count()).select_from(City)))
    geography.starter(db);db.commit()
    second=(db.scalar(select(func.count()).select_from(Country)),db.scalar(select(func.count()).select_from(Region)),db.scalar(select(func.count()).select_from(City)))
    assert first==second
    assert db.get(WorkspaceSettings,1).geo_manifest['full_geography_loaded'] is False

def make_geo_fixture(path):
    data={'countries.json':[{'iso2':'IN','name':'India','phonecode':'91'}], 'states.json':[{'id':1,'country_code':'IN','name':'Karnataka','state_code':'KA'}], 'cities.json.gz':[{'id':500,'country_code':'IN','state_id':1,'name':'Bengaluru'}]}
    manifest={'tag':'test-fixture','files':{}}
    for name,content in data.items():
        raw=json.dumps(content).encode();raw=gzip.compress(raw) if name.endswith('.gz') else raw
        (path/name).write_bytes(raw);manifest['files'][name]={'sha256':hashlib.sha256(raw).hexdigest()}
    (path/'manifest.json').write_text(json.dumps(manifest))

def test_geography_full_import_checks_minimums(db,tmp_path):
    make_geo_fixture(tmp_path)
    with pytest.raises(ValueError,match='global-coverage'):geography.import_full(db,tmp_path)

def test_geography_checksum_rejected(db,tmp_path):
    make_geo_fixture(tmp_path);(tmp_path/'states.json').write_text('[]')
    with pytest.raises(ValueError,match='Checksum'):geography.import_full(db,tmp_path,require_global=False)

def test_geography_fixture_idempotent_no_duplicate_city(db,tmp_path):
    make_geo_fixture(tmp_path)
    geography.import_full(db,tmp_path,require_global=False);db.commit()
    geography.import_full(db,tmp_path,require_global=False);db.commit()
    assert db.scalar(select(func.count()).select_from(City).where(City.external_id==500))==1

@pytest.mark.parametrize('name',['resume.pdf','resume.docx','resume.doc','resume.exe'])
def test_mismatched_document_container_rejected(name):
    with pytest.raises((ValueError, __import__('zipfile').BadZipFile)):validate_file(name,b'plain text, not the advertised format')

def test_valid_docx_package_and_extraction():
    from docx import Document
    from app.services.documents import extract_isolated
    d=Document();d.add_paragraph('Python and PostgreSQL engineer');out=io.BytesIO();d.save(out)
    assert validate_file('candidate.docx',out.getvalue())[0]=='candidate.docx'
    assert 'PostgreSQL' in extract_isolated(out.getvalue(),'docx')

def test_attachment_does_not_refresh_resume_date(logged):
    c=create(logged)
    logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('old.txt',b'Old resume','text/plain')},data={'document_date':'2025-01-01'})
    r=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('cover.txt',b'cover letter','text/plain')},data={'document_type':'cover_letter','document_date':utcnow().date().isoformat()})
    assert r.status_code==201
    assert logged.get(f"/api/candidates/{c['id']}").json()['resume_updated_date']=='2025-01-01'

def test_source_referral_is_preserved_per_version(logged,db):
    from app.models import Source
    source=db.scalar(select(Source).where(Source.name=='Referral'))
    c=create(logged,source_id=source.id,referred_by_name='Example Referrer',referred_by_email='ref@example.test')
    r=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('ref.txt',b'Referral profile','text/plain')})
    assert r.json()['resume']['referral_name']=='Example Referrer'

def test_embedding_queued_after_profile_change(logged,db):
    ws=db.get(WorkspaceSettings,1);ws.ai_enabled=True;ws.semantic_enabled=True;db.commit()
    c=create(logged)
    assert db.scalar(select(func.count()).select_from(WorkItem).where(WorkItem.kind=='embed_candidate'))==1
    r=logged.put(f"/api/candidates/{c['id']}",json={'full_name':'Updated Example','email':'asha@example.test','row_version':c['row_version']});assert r.status_code==200
    assert db.scalar(select(func.count()).select_from(WorkItem).where(WorkItem.kind=='embed_candidate'))==2

def test_embedding_not_written_when_model_changed(logged,db,monkeypatch):
    c=create(logged);candidate=db.get(Candidate,c['id']);ws=db.get(WorkspaceSettings,1);ws.ai_enabled=True;ws.semantic_enabled=True;db.commit()
    def inference(text,model):
        ws.embedding_model='different-local-model';db.commit();return [0.01]*768
    monkeypatch.setattr(ai,'embed_text',inference);ai.update_embedding(db,candidate);db.commit()
    assert db.get(CandidateEmbedding,candidate.id) is None

@pytest.mark.parametrize('function,args',[(ai.embed_text,('profile','model:cloud')),(ai.chat_json,('model:cloud',object,'system','text'))])
def test_cloud_models_rejected_before_network(function,args):
    with pytest.raises(ai.AIUnavailable,match='Cloud'):function(*args)

def test_infected_rescan_removes_previous_search_text(logged,db,monkeypatch):
    from app import worker
    c=create(logged);r=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('resume.txt',b'RescanUniqueWord','text/plain')}).json()['resume']
    worker.run_once();assert logged.get('/api/candidates?q=RescanUniqueWord').json()['total']==1
    monkeypatch.setattr(worker,'scan_bytes',lambda data:'infected')
    worker.perform(0,'parse_resume',{'resume_id':r['id']})
    assert logged.get('/api/candidates?q=RescanUniqueWord').json()['total']==0
    assert logged.get(f"/api/resumes/{r['id']}/download").status_code==423

def test_purge_requires_archive(logged,db):
    c=create(logged)
    with pytest.raises(ValueError,match='archived'):purge_candidate(db,c['id'])

def test_purge_removes_bytes_and_retains_nonpersonal_audit(logged,db):
    c=create(logged);logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('resume.txt',b'Private text','text/plain')})
    logged.post(f"/api/candidates/{c['id']}/archive")
    result=purge_candidate(db,c['id']);db.commit();db.expire_all()
    assert result['resume_versions_removed']==1 and db.get(Candidate,c['id']) is None
    assert db.scalar(select(func.count()).select_from(Resume))==0
    assert db.scalar(select(AuditEvent).where(AuditEvent.action=='candidate.host_purged')) is not None

def test_stage_only_update_preserves_note(logged):
    c=create(logged);j=logged.post('/api/jobs',json={'title':'Python Engineer','client':'Example Client'}).json()
    a=logged.post('/api/applications',json={'candidate_id':c['id'],'job_id':j['id'],'note':'Preserve this note'}).json()
    assert logged.put(f"/api/applications/{a['id']}/stage",json={'stage':'interview'}).status_code==200
    assert logged.get('/api/applications').json()[0]['note']=='Preserve this note'

@pytest.mark.parametrize('row',[{'full_name':'Test','status_id':'7'},{'full_name':'Test','current_location_id':'123'}])
def test_unmapped_legacy_ids_rejected(db,row):
    with pytest.raises(ValueError,match='Resolve legacy'):row_to_schema(db,row)

def test_import_blank_preserves_zero_and_contact(logged,db):
    c=create(logged,notice_days=0,current_salary=0)
    data=row_to_schema(db,{'full_name':'Updated Name','email':'','notice_days':''},db.get(Candidate,c['id']))
    assert data.email=='asha@example.test' and data.notice_days==0 and data.current_salary==0

def test_utc_aware_reminder_required(logged):
    c=create(logged)
    assert logged.post('/api/reminders',json={'candidate_id':c['id'],'title':'Call','due_at':'2026-10-20T10:00:00','assigned_to_id':1}).status_code==422
