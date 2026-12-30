"""Index for bounded auto-completion of elapsed bookings."""
from alembic import op
import sqlalchemy as sa
revision = 'rsvx_auto_complete_01'
down_revision = 'rsvx_schedule_publish_01'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index('ix_appointments_confirmed_end', 'appointments', ['ends_at', 'id'],
                    postgresql_where=sa.text("status = 'confirmed'"))


def downgrade():
    op.drop_index('ix_appointments_confirmed_end', table_name='appointments')
