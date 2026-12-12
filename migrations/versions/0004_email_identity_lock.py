"""Serialize new email identity claims while retaining legacy duplicate records."""
from alembic import op
import sqlalchemy as sa
revision='0004'
down_revision='0003'
branch_labels=None
depends_on=None
def upgrade():
    if 'candidate_email_locks' not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table('candidate_email_locks',sa.Column('key',sa.String(64),primary_key=True))
def downgrade():
    op.drop_table('candidate_email_locks')
