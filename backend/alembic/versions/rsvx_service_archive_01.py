"""Archive services without removing historical foreign keys."""
from alembic import op
import sqlalchemy as sa
revision='rsvx_service_archive_01'
down_revision='rsvx_employee_archive_01'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('services',sa.Column('archived_at',sa.DateTime(timezone=True),nullable=True))
    op.create_check_constraint(op.f('ck_services_archived_inactive'),'services','archived_at IS NULL OR NOT is_active')

def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM services WHERE archived_at IS NOT NULL) THEN RAISE EXCEPTION 'Archived services exist; review before downgrade'; END IF; END $$""")
    op.drop_constraint(op.f('ck_services_archived_inactive'),'services',type_='check')
    op.drop_column('services','archived_at')
