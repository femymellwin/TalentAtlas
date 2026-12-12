"""Loopback-only UI review with a separate database and synthetic candidates.
Run with the isolated build Python. Never uses a VM or production database.
"""
import base64,os,secrets,sys
from pathlib import Path
root=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(root))
folder=root/'.local-preview';folder.mkdir(exist_ok=True)
os.environ.update(TESTING='true',APP_ENV='development',EVALUATION_MODE='false',ROOT_PATH='',DATABASE_URL='sqlite:///'+str(folder/'talentatlas_preview.db'),SECRET_KEY='local-preview-only-'+secrets.token_hex(32),ENCRYPTION_KEY=base64.urlsafe_b64encode(b'L'*32).decode(),BASE_URL='http://127.0.0.1:8793',ALLOWED_HOSTS='localhost,127.0.0.1',MALWARE_SCAN_REQUIRED='false',REQUIRE_ADMIN_MFA='false')
from app.db import Base,engine,SessionLocal
from app.models import User,Candidate,WorkspaceSettings
from app.cli import seed
from app.demo import populate
from app.security import password_hash,new_session
from sqlalchemy import select,func
Base.metadata.create_all(engine)
with SessionLocal() as db:
 seed(db,'starter')
 user=db.scalar(select(User).where(User.email=='preview@example.invalid'))
 if not user:
  user=User(email='preview@example.invalid',full_name='Alex Morgan',role='admin',password_hash=password_hash(secrets.token_urlsafe(30)));db.add(user);db.commit()
 if not db.scalar(select(func.count()).select_from(Candidate)):populate(db)
 ws=db.get(WorkspaceSettings,1);ws.organization='Talent team';db.commit()
from app.main import app
from fastapi.responses import RedirectResponse
@app.get('/preview',include_in_schema=False)
def local_preview_entry():
 with SessionLocal() as db:
  user=db.scalar(select(User).where(User.email=='preview@example.invalid'))
  token,session=new_session(db,user);db.commit()
 response=RedirectResponse('/',status_code=303)
 response.set_cookie('atlas_session',token,httponly=True,samesite='lax',path='/')
 return response
if __name__=='__main__':
 import uvicorn
 print('Local UI review: http://127.0.0.1:8793/preview (synthetic data only)',flush=True)
 uvicorn.run(app,host='127.0.0.1',port=8793,access_log=False)
