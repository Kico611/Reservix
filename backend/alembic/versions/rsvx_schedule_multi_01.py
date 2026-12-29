"""Allow multiple working intervals in dated schedule overrides."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = 'rsvx_schedule_multi_01'
down_revision = 'rsvx_auth_cleanup_01'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('schedule_overrides', sa.Column('extra_intervals', JSONB(none_as_null=True), nullable=True))
    op.create_check_constraint(op.f('ck_schedule_overrides_extra_intervals'), 'schedule_overrides',
        "extra_intervals IS NULL OR (NOT is_day_off AND jsonb_typeof(extra_intervals) = 'array')")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM schedule_overrides WHERE extra_intervals IS NOT NULL) THEN
        RAISE EXCEPTION 'Cannot downgrade while multi-interval exceptions exist'; END IF; END $$""")
    op.drop_constraint(op.f('ck_schedule_overrides_extra_intervals'), 'schedule_overrides', type_='check')
    op.drop_column('schedule_overrides', 'extra_intervals')
