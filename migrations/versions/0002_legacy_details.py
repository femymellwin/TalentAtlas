"""Preserve original imported values without inventing compensation units."""
from alembic import op
import sqlalchemy as sa
revision='0002'
down_revision='0001'
branch_labels=None
depends_on=None
def upgrade():
    # MySQL 0001 uses current metadata for this initial evaluation port.
    if 'legacy_details' not in [c['name'] for c in sa.inspect(op.get_bind()).get_columns('candidates')]:
        op.add_column('candidates',sa.Column('legacy_details',sa.JSON(),nullable=True))
def downgrade():
    op.drop_column('candidates','legacy_details')
