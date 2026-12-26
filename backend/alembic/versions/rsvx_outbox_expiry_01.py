"""Add optional outbox expiry metadata without changing queued messages."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_outbox_expiry_01"
down_revision = "rsvx_health_schedule_01"
branch_labels = None
depends_on = None

OLD_STATUS = "status IN ('pending', 'sending', 'sent', 'failed', 'unknown')"
NEW_STATUS = "status IN ('pending', 'sending', 'sent', 'failed', 'unknown', 'expired')"


def upgrade():
    op.add_column("outbound_messages", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint(op.f("ck_outbound_messages_valid_status"), "outbound_messages", type_="check")
    op.create_check_constraint(op.f("ck_outbound_messages_valid_status"), "outbound_messages", NEW_STATUS)
    op.create_index("ix_outbound_messages_pending_expiry", "outbound_messages",
                    ["channel_id", "expires_at", "id"],
                    postgresql_where=sa.text("status = 'pending' AND expires_at IS NOT NULL"))


def downgrade():
    # Never silently convert terminal expired rows back into sendable messages.
    # Restoring the old constraint fails transactionally if expired rows exist.
    op.drop_index("ix_outbound_messages_pending_expiry", table_name="outbound_messages")
    op.drop_constraint(op.f("ck_outbound_messages_valid_status"), "outbound_messages", type_="check")
    op.create_check_constraint(op.f("ck_outbound_messages_valid_status"), "outbound_messages", OLD_STATUS)
    op.drop_column("outbound_messages", "expires_at")
