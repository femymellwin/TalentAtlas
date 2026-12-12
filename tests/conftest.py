import os,base64,re,tempfile
from pathlib import Path
os.environ.setdefault('TESTING','true')
os.environ.setdefault('APP_ENV','development')
os.environ.setdefault('DATABASE_URL','sqlite:///'+str(Path(tempfile.gettempdir())/'talent_atlas_test.db'))
os.environ.setdefault('SECRET_KEY','test-only-not-for-deployment-'+'x'*50)
os.environ.setdefault('ENCRYPTION_KEY',base64.urlsafe_b64encode(b'T'*32).decode())
os.environ.setdefault('ALLOWED_HOSTS','testserver,localhost,127.0.0.1')
os.environ.setdefault('BASE_URL','http://testserver')
os.environ.setdefault('MALWARE_SCAN_REQUIRED','false')
os.environ.setdefault('REQUIRE_ADMIN_MFA','false')
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.db import Base,engine,SessionLocal
if not os.environ['TESTING'].lower() == 'true' or '_test' not in (engine.url.database or ''):
    raise RuntimeError('Tests destroy tables. DATABASE_URL must point to a dedicated database whose name contains _test.')
if engine.dialect.name == 'postgresql':
    from sqlalchemy import text
    with engine.begin() as connection:
        connection.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
from app import models
from app.main import app
from app.cli import seed
from app.security import password_hash
PASSWORD='Testing-only long passphrase 492!'
HASH=password_hash(PASSWORD)

@pytest.fixture(autouse=True)
def database():
    Base.metadata.drop_all(engine);Base.metadata.create_all(engine)
    if engine.dialect.name=='postgresql':
        from sqlalchemy import text
        with engine.begin() as c:
            c.execute(text("ALTER TABLE candidates ADD COLUMN search_vector tsvector GENERATED ALWAYS AS (to_tsvector('simple',coalesce(search_document,''))) STORED"))
    with SessionLocal() as db:
        seed(db,geo='none')
        db.add_all([models.Country(code='IN',name='India'),models.Country(code='AE',name='United Arab Emirates'),models.Country(code='US',name='United States')]);db.flush()
        ka=models.Region(country_code='IN',name='Karnataka',code='IN-KA');tg=models.Region(country_code='IN',name='Telangana',code='IN-TG');du=models.Region(country_code='AE',name='Dubai',code='AE-DU')
        db.add_all([ka,tg,du]);db.flush()
        db.add_all([models.City(name='Bengaluru',aliases='Bangalore',country_code='IN',region_id=ka.id),models.City(name='Hyderabad',country_code='IN',region_id=tg.id),models.City(name='Dubai',country_code='AE',region_id=du.id)])
        for role in ['admin','recruiter','viewer']:
            db.add(models.User(full_name=role.title()+' Test',email=role+'@example.test',role=role,password_hash=HASH))
        db.commit()
    yield
    Base.metadata.drop_all(engine)

@pytest.fixture
def db():
    with SessionLocal() as s:yield s

@pytest.fixture
def client():
    with TestClient(app,raise_server_exceptions=False) as c:yield c

def sign_in(client,role='admin'):
    page=client.get('/login');token=re.search('name="csrf" value="([^"]+)"',page.text).group(1)
    response=client.post('/api/auth/login',json={'email':role+'@example.test','password':PASSWORD,'otp':'','csrf':token})
    assert response.status_code==200,response.text
    token=client.get('/api/me').json()['csrf_token'];client.headers['X-CSRF-TOKEN']=token
    return client

@pytest.fixture
def logged(client):return sign_in(client)

def create(client,**kwargs):
    data={'full_name':'Asha Example','email':'asha@example.test','skills':['Python','AWS'],'experience_years':5,'country_code':'IN','city_id':1,'notice_days':0}
    data.update(kwargs)
    r=client.post('/api/candidates',json=data)
    assert r.status_code==201,r.text
    return r.json()
