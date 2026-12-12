"""Keep worker due times at microsecond precision on MySQL."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import DATETIME
revision='0003'
down_revision='0002'
branch_labels=None
depends_on=None
def upgrade():
    bind=op.get_bind()
    if bind.dialect.name=='mysql':
        inspector=sa.inspect(bind)
        for table in inspector.get_table_names():
            for c in inspector.get_columns(table):
                if isinstance(c['type'],sa.DateTime):
                    op.alter_column(table,c['name'],type_=DATETIME(fsp=6),existing_type=c['type'],existing_nullable=c['nullable'])
def downgrade():
    pass
