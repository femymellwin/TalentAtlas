"""Opt-in, synthetic demonstration records. Never called by production initialization."""
import secrets
from datetime import timedelta
from sqlalchemy import select, func
from .db import utcnow
from .models import User, Candidate, City, Source, Note, Reminder, Pool, PoolMember, Job, Application, ApplicationEvent, WorkspaceSettings
from .schemas import CandidateIn
from .security import password_hash
from .services.candidates import save_candidate
from .services.documents import store_resume

NAMES=['Aarav Mehta','Ananya Rao','Rohan Desai','Meera Iyer','Vikram Shah','Priya Nair','Arjun Kapoor','Kavya Menon','Aditya Sen','Isha Verma','Karan Malhotra','Neha Reddy','Sahil Joshi','Diya Kulkarni','Rahul Bhat','Anika Sethi','Rishi Khanna','Tara Das','Dev Patel','Nisha Sharma','Akash Jain','Leela Thomas','Ravi Prakash','Sana Qureshi']
ROLES=[('Senior DevOps Engineer',['AWS','Terraform','Kubernetes','Docker','Python'],'Platform engineering and reliable cloud infrastructure'),('Data Engineer',['Python','SQL','Apache Spark','Airflow','PostgreSQL'],'Building dependable data platforms and analytics pipelines'),('Full Stack Developer',['React','TypeScript','Node.js','PostgreSQL'],'Thoughtful products, from interface to database'),('Cloud Solutions Architect',['AWS','Azure','Terraform','Networking'],'Practical architecture for growing engineering teams'),('Machine Learning Engineer',['Python','PyTorch','Machine Learning','SQL'],'Applied machine learning and production model delivery'),('QA Automation Engineer',['Playwright','Selenium','API Testing','JavaScript'],'Reliable releases through thoughtful test automation')]

def populate(db):
    if db.scalar(select(func.count()).select_from(Candidate)):
        raise ValueError('Demo seeding requires an empty candidate database. It will not mix synthetic and real profiles.')
    admin=db.scalar(select(User).where(User.active.is_(True),User.role=='admin'))
    if not admin: raise ValueError('Create an administrator with bootstrap-admin first.')
    ws=db.get(WorkspaceSettings,1); ws.organization='Atlas Demo - synthetic data'
    recruiters=[admin]
    for name,email in [('Maya Recruiter','maya.demo@example.invalid'),('Sam Recruiter','sam.demo@example.invalid')]:
        u=User(full_name=name,email=email,role='recruiter',password_hash=password_hash(secrets.token_urlsafe(30)),force_password_change=True)
        db.add(u); recruiters.append(u)
    db.flush()
    cities=[db.scalar(select(City).where(City.name==name)) for name in ['Bengaluru','Hyderabad','Pune','Chennai','Mumbai','Gurugram','Dubai','Singapore']]
    cities=[c for c in cities if c]
    sources=list(db.scalars(select(Source).where(Source.name.in_(['LinkedIn','Email','Referral','Job portal','Direct application']))))
    people=[];now=utcnow()
    for i,name in enumerate(NAMES):
        role,skills,headline=ROLES[i%len(ROLES)];city=cities[i%len(cities)];source=sources[i%len(sources)]
        data=CandidateIn(full_name=name,email=f'candidate{i+1}@example.invalid',phone=f'+91900000{i+1:04d}',
             current_title=role,current_company=['Northstar Labs (demo)','Cedar Systems (demo)','Orbit Digital (demo)','Lumen Works (demo)'][i%4],
             headline=role+' | '+ ' | '.join(skills[:2]),summary=f'SYNTHETIC DEMONSTRATION PROFILE. {headline}. This fictional candidate record is provided only to demonstrate application workflows.',
             skills=skills,experience_years=round(2.0+(i%12)*.7,1),country_code=city.country_code,region_id=city.region_id,city_id=city.id,
             preferred_city_ids=[cities[(i+1)%len(cities)].id],notice_days=[0,15,30,60,90][i%5],
             work_mode=['hybrid','remote','onsite'][i%3],willing_to_relocate=i%2==0,employment_type='permanent',
             source_id=source.id,source_detail='Synthetic demonstration',referred_by_name='Demo Referrer' if source.is_referral else '',
             referred_by_email='referrer@example.invalid' if source.is_referral else '',
             owner_id=recruiters[i%3].id,consent_status='consented' if i%4 else 'unrecorded',status=['new','screening','shortlisted','contacted','interview','offer'][i%6],
             education='B.E. Computer Science (synthetic)',languages='English, Hindi',expected_salary=1200000+i*75000,
             currency='INR',salary_period='annual')
        c=save_candidate(db,data,recruiters[i%3]);people.append(c)
        for v in range(1,3 if i%4==0 else 2):
            text=f'{name}\nSYNTHETIC RESUME - NOT A REAL PERSON\n{role}\n{headline}\nSkills: '+', '.join(skills)+f'\nExperience: {data.experience_years} years\nRevision {v}\n'
            r,_=store_resume(db,c.id,f'demo-{i+1}-v{v}.txt',text.encode(),admin.id,document_date=(now-timedelta(days=(i*9)%180)).date(),source_id=source.id,referral_name=data.referred_by_name,referral_email=data.referred_by_email)
            r.created_at=now-timedelta(days=(i*3)%25)
            c.latest_resume_at=r.created_at
        c.created_at=now-timedelta(days=(i*7)%29,hours=i%10);c.updated_at=now-timedelta(hours=i*3)
        if i<9:
            db.add(Note(candidate_id=c.id,author_id=admin.id,kind='screening',body='Synthetic note: confirm preferred work arrangement and discuss the role scope before scheduling the technical conversation.'))
            db.add(Reminder(candidate_id=c.id,assigned_to_id=admin.id,title=['Confirm interview availability','Share role details','Review updated resume'][i%3],due_at=now+timedelta(days=i-2,hours=2)))
    db.flush()
    for n,desc,mod in [('Platform engineering','Cloud, infrastructure and reliability specialists.',0),('Data & intelligence','Data platforms, analytics and applied machine learning.',1),('Product builders','Full-stack and product-focused engineers.',2)]:
        pool=Pool(name=n,description=desc,created_by_id=admin.id);db.add(pool);db.flush()
        for c in people[mod::3]:db.add(PoolMember(pool_id=pool.id,candidate_id=c.id))
    for i,(title,skills,description) in enumerate(ROLES[:3]):
        job=Job(title=title,client='Cedar Systems (synthetic)',description=description+' - demonstration requirement only.',required_skills=skills[:3],experience_min=3,experience_max=10,owner_id=admin.id)
        db.add(job);db.flush()
        for n,c in enumerate(people[i::6][:3]):
            stage=['submitted','screening','interview'][n];a=Application(candidate_id=c.id,job_id=job.id,stage=stage,created_by_id=admin.id);db.add(a);db.flush();db.add(ApplicationEvent(application_id=a.id,stage=stage,actor_id=admin.id))
    db.commit()
