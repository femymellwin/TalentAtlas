#!/usr/bin/env python3
"""Destructive-schema CI companion; DML is rolled back. Dedicated *_test DB only.
Run AFTER alembic upgrade head, not against a development or production database.
This script is provided for target PostgreSQL validation; not executed in the build sandbox.
"""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from app.db import engine
from app.models import User, Candidate, CandidateEmbedding, WorkspaceSettings, Resume, AuditEvent
from app.schemas import SearchFilters


def main():
    if engine.dialect.name != 'postgresql' or '_test' not in (engine.url.database or '') or os.getenv('TESTING')!='true':
        raise SystemExit('Requires TESTING=true and a dedicated PostgreSQL database containing _test in its name.')
    with engine.connect() as connection:
        transaction = connection.begin()
        db = Session(bind=connection)
        try:
            tables = connection.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")).scalar()
            assert tables >= 30, tables
            db.add(WorkspaceSettings(id=1,geo_manifest={}))
            user = User(email='smoke@example.test',full_name='Smoke fixture',role='admin',password_hash='unusable-smoke-hash')
            db.add(user); db.flush()
            a = Candidate(full_name='PG smoke A',headline='Cloud engineer',search_document='Python Terraform platform engineer',experience_years=5)
            b = Candidate(full_name='PG smoke B',headline='Designer',search_document='Figma designer',experience_years=2)
            db.add_all([a,b]);db.flush()
            assert connection.execute(text("SELECT count(*) FROM candidates WHERE search_vector @@ websearch_to_tsquery('simple','Python Terraform')")).scalar()==1
            db.add(CandidateEmbedding(candidate_id=a.id,embedding=[1.0]+[0.0]*767,model='fixture',document_hash='a'*64))
            db.add(CandidateEmbedding(candidate_id=b.id,embedding=[0.0,1.0]+[0.0]*766,model='fixture',document_hash='b'*64));db.flush()
            result=connection.execute(text('SELECT candidate_id FROM candidate_embeddings ORDER BY embedding <=> CAST(:query AS vector) LIMIT 1'), {'query':'['+','.join(['1']+['0']*767)+']'}).scalar()
            assert result==a.id
            from sqlalchemy import inspect
            indexes=inspect(connection).get_indexes('resumes')
            assert any(x['name']=='one_primary_resume' and x['unique'] for x in indexes)
            event=AuditEvent(actor_id=user.id, action='smoke',entity_type='candidate',entity_id=str(a.id),detail={})
            db.add(event);db.flush()
            denied=False
            try:
                with connection.begin_nested():
                    connection.execute(text("UPDATE audit_events SET action='changed' WHERE id=:id"), {'id':event.id})
            except DBAPIError:
                denied=True
            assert denied, 'Audit mutation trigger is missing'
            print('PASS: migrated tables, generated full-text vector, vector distance, partial index and audit immutability.')
            print('This smoke test does not replace runtime-role, concurrency, performance or restore acceptance tests.')
        finally:
            db.close();transaction.rollback()

if __name__=='__main__':main()
