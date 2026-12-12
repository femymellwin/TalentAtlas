#!/usr/bin/env python3
"""Render PostgreSQL DDL without connecting to a PostgreSQL server. This is not an integration test."""
import importlib.util, io, os, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
os.environ.setdefault('DATABASE_URL','sqlite://')
os.environ.setdefault('TESTING','true')
from alembic.migration import MigrationContext
from alembic.operations import Operations

def render():
    stream=io.StringIO()
    context=MigrationContext.configure(dialect_name='postgresql',opts={'as_sql':True,'output_buffer':stream})
    spec=importlib.util.spec_from_file_location('initial',ROOT/'migrations/versions/0001_initial.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with Operations.context(context):module.upgrade()
    sql=stream.getvalue()
    assert 'WHERE is_primary IS TRUE' in sql
    assert 'vector(768)' in sql and 'USING hnsw' in sql
    assert 'USING gin(search_vector)' in sql and 'CREATE TRIGGER audit_immutable' in sql
    return sql

if __name__=='__main__':
    output=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'docs/schema.postgresql.sql'
    output.write_text(render())
    print('Rendered PostgreSQL schema:',output)
