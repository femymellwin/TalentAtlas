import io,zipfile,re,json
import datetime as dt
import pytest
from sqlalchemy import select,func
from app.models import *
from app.db import utcnow,SessionLocal
from app.security import new_totp,totp_at,verify_totp
from app.schemas import CandidateIn,SearchFilters
from app.services.documents import inspect_archive,validate_file,extract_isolated
from app.services.search import search_candidates
from app.routers.candidates import safe_csv
from conftest import sign_in,create,PASSWORD

@pytest.mark.parametrize('path',['/','/candidates','/candidates/new','/intake','/pools','/jobs','/reminders','/analytics','/saved-searches','/admin','/audit','/security'])
def test_html_pages(logged,path):
 r=logged.get(path);assert r.status_code==200,r.text;assert 'Talent Atlas' in r.text

def test_unauthenticated_redirect_and_api(client):
 assert client.get('/candidates',follow_redirects=False).status_code==303
 assert client.get('/api/candidates').status_code==401

def test_csrf_required(logged):
 del logged.headers['X-CSRF-TOKEN']
 assert logged.post('/api/candidates',json={'full_name':'Blocked User'}).status_code==403

def test_origin_rejected(logged):
 assert logged.post('/api/candidates',json={'full_name':'Blocked User'},headers={'Origin':'https://evil.invalid'}).status_code==403

def test_bad_login_generic(client):
 page=client.get('/login');csrf=re.search('name="csrf" value="([^"]+)"',page.text).group(1)
 r=client.post('/api/auth/login',json={'email':'missing@example.test','password':'wrong','csrf':csrf})
 assert r.status_code==401 and 'Sign-in failed' in r.text

def test_viewer_permissions(client):
 sign_in(client,'viewer')
 assert client.get('/api/candidates').status_code==200
 assert client.post('/api/candidates',json={'full_name':'Forbidden Person'}).status_code==403
 assert client.get('/api/admin/users').status_code==403
 assert client.get('/intake').status_code==403

def test_recruiter_admin_boundary(client):
 sign_in(client,'recruiter');c=create(client)
 assert client.put('/api/candidates/'+str(c['id']),json={'full_name':'Asha Edited','row_version':c['row_version']}).status_code==200
 assert client.post('/api/candidates/'+str(c['id'])+'/archive').status_code==403
 assert client.post('/api/admin/users',json={'full_name':'Other User','email':'other@example.test'}).status_code==403

def test_create_normalizes_and_stores(logged,db):
 c=create(logged,email='ASHA@EXAMPLE.TEST',phone='+91 90000 11111',skills=['python','Python','aws'])
 assert c['email']=='asha@example.test';assert c['phone']=='+919000011111'
 assert sorted(c['skills'])==['AWS','Python'];assert c['notice_days']==0
 assert db.scalar(select(func.count()).select_from(Candidate))==1
 assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='candidate.created'))==1

def test_duplicate_email_conflict(logged):
 create(logged);r=logged.post('/api/candidates',json={'full_name':'Duplicate Person','email':'asha@example.test'});assert r.status_code==409

def test_blank_identity_not_duplicate(logged):
 a=create(logged,email=None,phone='');b=create(logged,full_name='Second Example',email=None,phone='');assert a['id']!=b['id']

def test_optimistic_lock(logged):
 c=create(logged);payload={'full_name':'First Update','row_version':c['row_version']}
 assert logged.put(f"/api/candidates/{c['id']}",json=payload).status_code==200
 assert logged.put(f"/api/candidates/{c['id']}",json=payload).status_code==409

def test_location_hierarchy_validation(logged):
 r=logged.post('/api/candidates',json={'full_name':'Wrong Country','country_code':'AE','city_id':1});assert r.status_code==422

def test_referral_details_required(logged,db):
 source=db.scalar(select(Source).where(Source.is_referral.is_(True)))
 assert logged.post('/api/candidates',json={'full_name':'Referral Person','source_id':source.id}).status_code==422
 assert logged.post('/api/candidates',json={'full_name':'Referral Person','source_id':source.id,'referred_by_name':'Referrer','referred_by_phone':'+919000011111'}).status_code==201

@pytest.mark.parametrize('payload',[{'experience_years':-1},{'notice_days':-1},{'expected_salary':-2},{'email':'not-email'},{'linkedin_url':'javascript:alert(1)'},{'skills':['']},{'role':'admin'}])
def test_candidate_invalid_fields(logged,payload):
 assert logged.post('/api/candidates',json={'full_name':'Invalid Example',**payload}).status_code==422

def test_zero_notice_excludes_unknown(logged):
 create(logged,notice_days=0);create(logged,email='b@example.test',notice_days=None);create(logged,email='c@example.test',notice_days=30)
 r=logged.get('/api/candidates?notice_max=0');assert r.status_code==200;assert r.json()['total']==1

def test_skill_all_any_aliases(logged):
 create(logged,skills=['Kubernetes','AWS']);create(logged,email='b@example.test',skills=['AWS']);create(logged,email='c@example.test',skills=['Python'])
 assert logged.get('/api/candidates?skills=k8s,AWS&skill_mode=all').json()['total']==1
 assert logged.get('/api/candidates?skills=k8s,Python&skill_mode=any').json()['total']==2

def test_salary_requires_units(logged):
 assert logged.get('/api/candidates?expected_salary_min=100').status_code==422

def test_search_ranges_rejected(logged):
 assert logged.get('/api/candidates?experience_min=10&experience_max=2').status_code==422

def test_keyword_and_sql_injection_string(logged):
 create(logged,headline='Senior platform engineer')
 assert logged.get('/api/candidates',params={'q':'platform'}).json()['total']==1
 r=logged.get('/api/candidates',params={'q':"' OR 1=1 --"});assert r.status_code==200
 assert logged.get('/api/candidates').json()['total']==1

def test_pagination(logged):
 for i in range(7):create(logged,email=f'person{i}@example.test')
 r=logged.get('/api/candidates?page_size=5&page=2').json();assert r['total']==7 and len(r['items'])==2

def test_city_alias_and_country(logged):
 r=logged.get('/api/locations/cities?country_code=IN&q=Bangalore');assert r.json()[0]['name']=='Bengaluru'
 assert logged.get('/api/locations/cities?country_code=AE&q=Bangalore').json()==[]
 assert len(logged.get('/api/locations/regions?country_code=IN').json())==2

def test_upload_version_dedup_primary(logged,db):
 c=create(logged)
 def upload(content):return logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('resume.txt',content,'text/plain')},data={'document_date':'2025-01-01'})
 r=upload(b'Python AWS engineer resume one');assert r.status_code==201,r.text
 r2=upload(b'Python AWS engineer resume one');assert r2.json()['created'] is False
 r3=upload(b'Python AWS engineer resume two');assert r3.json()['resume']['version']==2
 assert db.scalar(select(func.count()).select_from(Resume).where(Resume.is_primary.is_(True)))==1
 versions=logged.get(f"/api/candidates/{c['id']}").json()['resumes'];assert len(versions)==2
 assert versions[0]['document_date']=='2025-01-01'

def test_quarantine_download(logged):
 c=create(logged);r=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('resume.txt',b'Candidate Python engineer','text/plain')}).json()
 assert logged.get('/api/resumes/'+str(r['resume']['id'])+'/download').status_code==423

def test_worker_parses_and_downloads(logged,db):
 from app.worker import run_once
 c=create(logged);r=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('resume.txt',b'UniqueTerm Heliotrope Kubernetes engineer','text/plain')}).json();rid=r['resume']['id']
 assert run_once() is True
 assert logged.get(f'/api/resumes/{rid}/text').json()['status']=='ready'
 assert logged.get(f'/api/resumes/{rid}/download').status_code==200
 assert logged.get('/api/candidates?q=Heliotrope').json()['total']==1

def test_no_future_document_date(logged):
 c=create(logged);future=(utcnow().date()+dt.timedelta(days=2)).isoformat()
 r=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('a.txt',b'Engineer resume','text/plain')},data={'document_date':future});assert r.status_code==422

def test_upload_type_rejected(logged):
 c=create(logged);r=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('x.php',b'<?php echo 1;?>','text/plain')});assert r.status_code==422

def test_freshness_is_not_upload_date(logged):
 c=create(logged);logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('a.txt',b'Engineer resume','text/plain')},data={'document_date':'2020-01-01'})
 assert logged.get('/api/candidates?freshness=stale').json()['total']==1
 assert logged.get('/api/candidates?freshness=fresh').json()['total']==0

def test_archive_and_restore(logged):
 c=create(logged);assert logged.post(f"/api/candidates/{c['id']}/archive").status_code==200
 assert logged.get('/api/candidates').json()['total']==0
 assert logged.get(f"/api/candidates/{c['id']}").status_code==404
 assert logged.post(f"/api/candidates/{c['id']}/restore").status_code==200
 assert logged.get('/api/candidates').json()['total']==1

def test_saved_search_ownership(logged):
 s=logged.post('/api/saved-searches',json={'name':'Admin private','filters':{'skills':['Python']},'shared':False}).json()
 sign_in(logged,'viewer');assert logged.get('/api/saved-searches').json()==[]
 assert logged.delete('/api/saved-searches/'+str(s['id'])).status_code==403

def test_pools_idempotent(logged):
 c=create(logged);p=logged.post('/api/pools',json={'name':'Cloud Talent'}).json()['id']
 for _ in range(2):assert logged.post(f'/api/pools/{p}/members',json={'candidate_ids':[c['id']]}).status_code==200
 assert logged.get('/api/pools').json()[0]['count']==1
 assert logged.get('/api/candidates?pool_id='+str(p)).json()['total']==1

def test_notes_and_followup(logged):
 c=create(logged);assert logged.post(f"/api/candidates/{c['id']}/notes",json={'body':'Discussed role scope.','kind':'call'}).status_code==200
 due=(utcnow()+dt.timedelta(days=1)).isoformat();r=logged.post('/api/reminders',json={'candidate_id':c['id'],'title':'Call candidate','due_at':due})
 assert r.status_code==201,r.text;rid=r.json()['id']
 assert logged.post(f'/api/reminders/{rid}/complete').status_code==200
 assert logged.get('/api/reminders').json()[0]['completed_at']

def test_timezone_required(logged):
 c=create(logged);r=logged.post('/api/reminders',json={'candidate_id':c['id'],'title':'Call','due_at':'2027-01-01T12:00:00'});assert r.status_code==422

def test_pipeline_history(logged,db):
 c=create(logged);j=logged.post('/api/jobs',json={'title':'DevOps Engineer','client':'Example Co','required_skills':['AWS']}).json()['id']
 a=logged.post('/api/applications',json={'candidate_id':c['id'],'job_id':j});assert a.status_code==201
 aid=a.json()['id'];assert logged.put(f'/api/applications/{aid}/stage',json={'stage':'interview'}).status_code==200
 assert db.scalar(select(func.count()).select_from(ApplicationEvent).where(ApplicationEvent.application_id==aid))==2
 assert logged.post('/api/applications',json={'candidate_id':c['id'],'job_id':j}).status_code==409

def test_job_match_evidence(logged):
 create(logged,skills=['AWS']);jid=logged.post('/api/jobs',json={'title':'Cloud Engineer','client':'Example Co','required_skills':['AWS','Terraform']}).json()['id']
 r=logged.get(f'/api/jobs/{jid}/matches').json();assert r['items'][0]['matched_skills']==['AWS'];assert r['items'][0]['missing_skills']==['Terraform']

def test_create_user_force_change(logged):
 r=logged.post('/api/admin/users',json={'full_name':'New Recruiter','email':'new@example.test','role':'recruiter'});assert r.status_code==201
 assert r.json()['user']['force_password_change'] is True
 assert len(r.json()['temporary_password'])>=15
 assert 'password_hash' not in r.text

def test_last_admin_guard(logged):
 me=logged.get('/api/me').json()['user'];r=logged.patch('/api/admin/users/'+str(me['id']),json={'active':False});assert r.status_code==409

def test_deactivation_rechecks_session(logged,db):
 sign_in(logged,'recruiter');u=db.scalar(select(User).where(User.role=='recruiter'));u.active=False;db.commit()
 assert logged.get('/api/candidates').status_code==401

def test_password_change_rotates_session(logged):
 old=logged.cookies.get('atlas_session');r=logged.post('/api/auth/password',json={'current_password':PASSWORD,'new_password':'A different long password 593!'});assert r.status_code==200
 assert logged.cookies.get('atlas_session')!=old

def test_rules_ai_when_offline(logged):
 r=logged.post('/api/ai/interpret',json={'prompt':'AWS and Terraform engineers in Bangalore with 4-8 years experience','use_ai':False});assert r.status_code==200,r.text
 data=r.json();assert data['requires_review'];assert data['filters']['city_id']==1;assert 'AWS' in data['filters']['skills'];assert data['filters']['experience_min']==4

def test_sensitive_search_not_allowed(logged):
 r=logged.post('/api/ai/interpret',json={'prompt':'Find candidates of a particular religion','use_ai':False});assert r.status_code==422

def test_semantic_requires_configuration(logged):
 assert logged.post('/api/ai/semantic',json={'prompt':'AWS engineers','use_ai':False}).status_code in (409,503)

def test_analytics_empty_and_populated(logged):
 a=logged.get('/api/analytics');assert a.status_code==200,a.text;assert a.json()['total_candidates']==0
 create(logged);a=logged.get('/api/analytics').json();assert a['total_candidates']==1;assert a['fresh_percent']==0

def test_security_headers(logged):
 r=logged.get('/');assert r.headers['x-frame-options']=='DENY';assert "script-src 'self'" in r.headers['content-security-policy'];assert r.headers['cache-control']=='no-store'

def test_request_body_limit(logged):
 r=logged.post('/api/candidates',content=b'{}',headers={'Content-Length':str(60*1024*1024),'Content-Type':'application/json'});assert r.status_code==413

def test_metrics_token_required(logged):assert logged.get('/metrics').status_code==401

def test_totp_roundtrip():
 secret=new_totp();step=int(utcnow().timestamp())//30;code=totp_at(secret,step)
 assert verify_totp(secret,code)==step;assert verify_totp(secret,code,last_step=step) is None

def test_csv_formula_escape():
 for value in ['=HYPERLINK("bad")','+SUM(1,1)','@cmd','-1+2','\tformula']:
  assert safe_csv(value).startswith("'")
 assert safe_csv('Normal name')=='Normal name'

def test_zip_path_traversal():
 b=io.BytesIO()
 with zipfile.ZipFile(b,'w') as z:z.writestr('../resume.txt','malicious')
 with pytest.raises(ValueError):inspect_archive(b.getvalue())

def test_zip_duplicate_basenames():
 b=io.BytesIO()
 with zipfile.ZipFile(b,'w') as z:z.writestr('one/resume.txt','a');z.writestr('two/resume.txt','b')
 with pytest.raises(ValueError):inspect_archive(b.getvalue())

def test_txt_extraction_subprocess():assert 'Python' in extract_isolated(b'Python engineer\nAWS','txt')

def test_pdf_signature_validation():
 with pytest.raises(ValueError):validate_file('resume.pdf',b'not a pdf')

def test_import_preview_commit(logged,db):
 from app.worker import run_once
 csv=b'full_name,email,skills,country,city,notice_days\nImported Person,import@example.test,Python,India,Bangalore,0\n'
 r=logged.post('/api/imports',files={'csv_file':('people.csv',csv,'text/csv')});assert r.status_code==202,r.text;bid=r.json()['id']
 assert run_once();b=logged.get(f'/api/imports/{bid}').json();assert b['status']=='preview_ready',b;assert b['failed']==0,b
 assert db.scalar(select(func.count()).select_from(Candidate))==0
 assert logged.post(f'/api/imports/{bid}/commit').status_code==200
 assert run_once();b=logged.get(f'/api/imports/{bid}').json();assert b['status']=='completed' and b['failed']==0,b
 db.expire_all();c=db.scalar(select(Candidate));assert c.email=='import@example.test' and c.notice_days==0
 assert db.get(ImportBatch,bid).csv_blob is None

def test_import_errors_block_commit(logged):
 from app.worker import run_once
 r=logged.post('/api/imports',files={'csv_file':('people.csv',b'full_name,email,country,city\nBad Location,bad@example.test,India,ImaginaryTown\n','text/csv')});bid=r.json()['id'];run_once()
 assert logged.get(f'/api/imports/{bid}').json()['failed']==1
 assert logged.post(f'/api/imports/{bid}/commit').status_code==409

def test_import_blank_identity_no_false_match(logged,db):
 from app.worker import run_once
 create(logged,email=None,phone='')
 r=logged.post('/api/imports',files={'csv_file':('people.csv',b'full_name,email,phone\nFresh Person,,\n','text/csv')},data={'mode':'upsert'});bid=r.json()['id'];run_once();logged.post(f'/api/imports/{bid}/commit');run_once()
 assert db.scalar(select(func.count()).select_from(Candidate))==2

def test_skill_alias_admin_conflict(logged):
 assert logged.post('/api/admin/skills',json={'name':'Different Skill','aliases':['aws']}).status_code==409
 assert logged.post('/api/admin/skills',json={'name':'New Technology','aliases':['newtech']}).status_code==200
