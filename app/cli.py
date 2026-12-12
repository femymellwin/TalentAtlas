"""Explicit setup and maintenance; never creates default credentials or demo data implicitly."""
import argparse
import getpass
import json
import os
import secrets
import tempfile
from pathlib import Path
from datetime import timedelta
from sqlalchemy import select, delete, func
from .config import settings
from .db import SessionLocal, utcnow
from .models import (WorkspaceSettings, User, Source, Skill, LoginSession, RateBucket, SearchEvent,
                     ImportBatch, Candidate, WorkItem)
from .security import password_hash, audit, revoke_sessions
from .schemas import normalize_email
from .services import geography

SKILLS = {'Python':['python3'], 'Java':['java se'], 'JavaScript':['javascript','js'], 'TypeScript':['ts'],
          'React':['reactjs','react.js'], 'Angular':['angularjs'], 'Node.js':['nodejs'], 'Django':[], 'FastAPI':[],
          'PHP':[], 'Laravel':[], 'C#':['csharp'], '.NET':['dotnet','asp.net'], 'Go':['golang'], 'Rust':[],
          'SQL':[], 'PostgreSQL':['postgres','psql'], 'MySQL':[], 'SQL Server':['mssql'], 'Oracle':[], 'MongoDB':[],
          'Redis':[], 'Elasticsearch':[], 'AWS':['amazon web services'], 'Azure':['microsoft azure'],
          'Google Cloud':['gcp'], 'Docker':[], 'Kubernetes':['k8s'], 'Terraform':[], 'Ansible':[], 'Jenkins':[],
          'GitHub Actions':[], 'GitLab CI':[], 'Linux':[], 'Windows Server':[], 'DevOps':[], 'SRE':[],
          'CI/CD':['cicd'], 'Git':[], 'PowerShell':[], 'Bash':[], 'Networking':[], 'Cybersecurity':[],
          'Data Engineering':[], 'Apache Spark':['pyspark'], 'Airflow':[], 'Snowflake':[], 'Databricks':[],
          'Power BI':['powerbi'], 'Tableau':[], 'Excel':[], 'Machine Learning':['ml'], 'Deep Learning':[],
          'PyTorch':[], 'TensorFlow':[], 'NLP':[], 'Generative AI':['genai'], 'LLM':['llms'], 'RAG':[],
          'Ollama':[], 'SAP':[], 'Salesforce':[], 'ServiceNow':[], 'ITIL':[], 'Scrum':[], 'Agile':[],
          'Product Management':[], 'Business Analysis':[], 'Figma':[], 'UX Design':[], 'UI Design':[],
          'Selenium':[], 'Playwright':[], 'Manual Testing':[], 'API Testing':[], 'JMeter':[],
          'Recruitment':[], 'Talent Acquisition':[], 'HR Operations':[], 'Finance':[], 'Accounting':[]}

def seed(db, geo='starter', directory=None):
    if settings.production and not settings.evaluation and geo != 'full':
        raise ValueError('Production initialization requires the full geography import, not the starter list.')
    if db.get(WorkspaceSettings, 1) is None:
        db.add(WorkspaceSettings(id=1, geo_manifest={})); db.flush()
    for name in ['LinkedIn','Email','Referral','Friend','Career website','Job portal','Agency','Direct application','Legacy import','Other']:
        if not db.scalar(select(Source).where(Source.name==name)):
            db.add(Source(name=name,is_referral=name=='Referral'))
    for name,aliases in SKILLS.items():
        if not db.scalar(select(Skill).where(Skill.normalized==name.casefold())):
            db.add(Skill(name=name,normalized=name.casefold(),aliases=aliases))
    db.flush()
    if geo=='starter': geography.starter(db)
    elif geo=='full':
        if not db.get(WorkspaceSettings, 1).geo_manifest.get('full_geography_loaded'):
            if directory: geography.import_full(db,Path(directory))
            else:
                with tempfile.TemporaryDirectory() as tmp:
                    geography.download(Path(tmp)); geography.import_full(db,Path(tmp))
    db.commit()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('seed'); p.add_argument('--geography',choices=['full','starter','none'],default='full'); p.add_argument('--directory')
    p=sub.add_parser('bootstrap-admin'); p.add_argument('--email',required=True); p.add_argument('--name',required=True)
    p=sub.add_parser('download-geography'); p.add_argument('directory',type=Path); p.add_argument('--tag',default=geography.DEFAULT_TAG)
    p=sub.add_parser('import-geography'); p.add_argument('directory',type=Path)
    p=sub.add_parser('recover-admin'); p.add_argument('--email',required=True); p.add_argument('--reset-mfa',action='store_true')
    sub.add_parser('reindex'); sub.add_parser('maintenance')
    sub.add_parser('demo')
    p=sub.add_parser('purge-candidate'); p.add_argument('candidate_id',type=int)
    args=parser.parse_args()
    if args.command=='download-geography':
        print(json.dumps(geography.download(args.directory,args.tag),indent=2)); return
    settings.validate()
    with SessionLocal() as db:
        if args.command=='seed':
            seed(db,args.geography,args.directory); print('Reference data initialized. No user accounts or demo candidates were created.')
        elif args.command=='bootstrap-admin':
            if db.scalar(select(func.count()).select_from(User)):
                raise SystemExit('Accounts already exist. Use Administration to add users or recover-admin for host-level recovery.')
            email=normalize_email(args.email)
            if not email: raise SystemExit('Email required.')
            pw=getpass.getpass('Administrator password (15+ characters): ')
            if pw!=getpass.getpass('Repeat password: '): raise SystemExit('Passwords differ.')
            u=User(email=email,full_name=args.name,role='admin',password_hash=password_hash(pw))
            db.add(u); db.flush(); audit(db,u.id,'user.bootstrap','user',u.id); db.commit()
            print('Administrator created. Set up MFA at first sign-in. No password is stored in this project.')
        elif args.command=='recover-admin':
            u=db.scalar(select(User).where(User.email==normalize_email(args.email),User.role=='admin'))
            if not u: raise SystemExit('Administrator not found.')
            if input('Type RECOVER to revoke sessions and reset this administrator: ')!='RECOVER': raise SystemExit('Cancelled.')
            pw=getpass.getpass('New administrator password (15+ characters): ')
            if pw!=getpass.getpass('Repeat password: '): raise SystemExit('Passwords differ.')
            u.password_hash=password_hash(pw); u.active=True; u.force_password_change=False
            if args.reset_mfa: u.mfa_secret=None; u.mfa_last_step=-1
            revoke_sessions(db,u.id); audit(db,None,'user.host_recovery','user',u.id,{'mfa_reset':args.reset_mfa}); db.commit()
            print('Administrator recovered; previous sessions revoked. Protect VM shell access as privileged access.')
        elif args.command=='import-geography':
            print(json.dumps(geography.import_full(db,args.directory),indent=2)); db.commit()
        elif args.command=='reindex':
            ws=db.get(WorkspaceSettings,1)
            if not ws or not(ws.ai_enabled and ws.semantic_enabled): raise SystemExit('Enable AI and semantic search in Administration first.')
            queued=0
            for cid in db.scalars(select(Candidate.id).where(Candidate.archived_at.is_(None))):
                w=db.scalar(select(WorkItem).where(WorkItem.dedupe_key==f'embed:{cid}'))
                if w and w.status in ['queued','running']: continue
                if w: w.status='queued'; w.attempts=0; w.error=''; w.available_at=utcnow()
                else: db.add(WorkItem(kind='embed_candidate',payload={'candidate_id':cid},dedupe_key=f'embed:{cid}'))
                queued+=1
            db.commit(); print(f'Queued {queued} profiles.')
        elif args.command=='maintenance':
            now=utcnow()
            for model,condition in [(LoginSession,LoginSession.expires_at<now),(RateBucket,RateBucket.window_start<now-timedelta(days=1)),(SearchEvent,SearchEvent.created_at<now-timedelta(days=90))]:
                db.execute(delete(model).where(condition))
            for b in db.scalars(select(ImportBatch).where(ImportBatch.created_at<now-timedelta(days=7),ImportBatch.status.not_in(['queued','running','applying']))):
                b.csv_blob=None; b.zip_blob=None
            db.commit(); print('Expired sessions, old throttle buckets/search telemetry and completed/abandoned import payloads cleaned. Candidates and audit history were not purged.')
        elif args.command=='purge-candidate':
            from .services.privacy import purge_candidate
            code=f'TA-{args.candidate_id:06d}'
            print('Permanently erases an archived profile, its resume bytes and linked retained import payloads. Backups/exports are separate.')
            if input(f'Type PURGE {code} to proceed: ')!=f'PURGE {code}': raise SystemExit('Cancelled.')
            result=purge_candidate(db,args.candidate_id); db.commit(); print(json.dumps(result))
        elif args.command=='demo':
            if settings.production: raise SystemExit('Synthetic data is prohibited in production mode.')
            from .demo import populate
            populate(db); print('Synthetic demonstration data created. This data does not represent real people.')

if __name__=='__main__': main()
