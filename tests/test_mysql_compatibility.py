import bcrypt
from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.dialects import mysql
from app.models import Resume, Candidate
from app.security import verify_password

def test_legacy_bcrypt_verification():
 password='legacy account password'
 encoded=bcrypt.hashpw(password.encode(),bcrypt.gensalt()).decode().replace('$2b$','$2y$',1)
 assert verify_password(password,encoded)
 assert not verify_password('wrong',encoded)

def test_mysql_document_capacity_and_partial_index():
 sql=str(CreateTable(Resume.__table__).compile(dialect=mysql.dialect()))
 assert 'LONGBLOB' in sql and 'LONGTEXT' in sql
 assert 'utf8mb4' in sql and 'InnoDB' in sql
 index=next(i for i in Resume.__table__.indexes if i.name=='one_primary_resume')
 assert index._ddl_if is not None

def test_legacy_duplicate_emails_preserved():
 assert not Candidate.__table__.c.email.unique

def test_prefixed_login_and_assets(client):
 from app.config import settings
 from app.main import app
 old=settings.root_path;old_app=app.root_path
 object.__setattr__(settings,'root_path','/talentatlas');app.root_path='/talentatlas'
 try:
  r=client.get('/talentatlas/login')
  assert r.status_code==200
  assert 'src="/talentatlas/static/prefix.js"' in r.text
  assert 'Path=/talentatlas/' in r.headers['set-cookie']
  assert client.get('/talentatlas/static/prefix.js').status_code==200
  r=client.get('/talentatlas/candidates',follow_redirects=False)
  assert r.status_code==303 and r.headers['location']=='/talentatlas/login'
 finally:
  object.__setattr__(settings,'root_path',old);app.root_path=old_app


def test_restored_archived_resume_is_processed(logged):
 from conftest import create
 from app.worker import run_once
 c=create(logged)
 result=logged.post(f"/api/candidates/{c['id']}/resumes",files={'file':('archive.txt',b'Preserved archived resume','text/plain')})
 rid=result.json()['resume']['id']
 assert logged.post(f"/api/candidates/{c['id']}/archive").status_code==200
 assert run_once()
 assert logged.post(f"/api/candidates/{c['id']}/restore").status_code==200
 assert run_once()
 assert logged.get(f"/api/resumes/{rid}/text").json()['status']=='ready'
