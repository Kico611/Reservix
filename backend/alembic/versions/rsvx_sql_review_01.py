"""Target channel-scoped queue, reminder, monitoring and lookup queries.

Local sandbox migration. Regular CREATE INDEX takes locks; apply with backend
stopped. Review plans and adapt migration strategy before production rollout.
"""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_sql_review_01"
down_revision = "rsvx_monitor_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_appointments_channel_reminder", "appointments",
        ["channel_id", "starts_at", "id"],
        postgresql_where=sa.text("status = 'confirmed' AND source = 'whatsapp'"))
    op.create_index("ix_outbound_messages_channel_pending_id", "outbound_messages",
        ["channel_id", "id"], postgresql_where=sa.text("status = 'pending'"))
    op.create_index("ix_outbound_messages_channel_monitor", "outbound_messages",
        ["channel_id", "status", "updated_at"],
        postgresql_where=sa.text("status IN ('pending','sending','unknown','failed')"))
    op.create_index("ix_outbound_messages_channel_lookup_age", "outbound_messages",
        ["channel_id", sa.text("coalesce(sent_at, created_at)"), "id"],
        postgresql_where=sa.text("status IN ('sent','unknown') AND provider_outbound_message_id IS NOT NULL"))


def downgrade():
    op.drop_index("ix_outbound_messages_channel_lookup_age", table_name="outbound_messages")
    op.drop_index("ix_outbound_messages_channel_monitor", table_name="outbound_messages")
    op.drop_index("ix_outbound_messages_channel_pending_id", table_name="outbound_messages")
    op.drop_index("ix_appointments_channel_reminder", table_name="appointments")
