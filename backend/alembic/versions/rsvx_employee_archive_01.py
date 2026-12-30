"""Logical employee deletion; retain booking history."""
from alembic import op
import sqlalchemy as sa
revision = 'rsvx_employee_archive_01'
down_revision = 'rsvx_auto_complete_01'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('employees', sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f('ck_employees_archived_inactive'), 'employees', 'archived_at IS NULL OR NOT is_active')

def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM employees WHERE archived_at IS NOT NULL) THEN RAISE EXCEPTION 'Archived employees exist; review data before downgrade'; END IF; END $$""")
    op.drop_constraint(op.f('ck_employees_archived_inactive'), 'employees', type_='check')
    op.drop_column('employees','archived_at')
