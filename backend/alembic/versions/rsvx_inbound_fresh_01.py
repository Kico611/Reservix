"""Persist ignored outcomes and per-sender inbound ordering."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_inbound_fresh_01"
down_revision = "rsvx_recovery_01"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("processed_webhook_messages", sa.Column("disposition", sa.String(30),
        nullable=False, server_default="processed"))
    op.create_check_constraint(op.f("ck_processed_webhook_messages_valid_disposition"),
        "processed_webhook_messages", "disposition IN ('processed', 'stale', 'future_timestamp', 'out_of_order', 'invalid_timestamp')")
    op.create_table("inbound_message_watermarks",
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("sender_type", sa.String(20), nullable=False),
        sa.Column("sender_value", sa.String(255), nullable=False),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("channel_id", "sender_type", "sender_value", name=op.f("pk_inbound_message_watermarks")),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"], ondelete="CASCADE",
            name=op.f("fk_inbound_message_watermarks_channel_id_whatsapp_channels")))


def downgrade():
    op.drop_table("inbound_message_watermarks")
    op.drop_constraint(op.f("ck_processed_webhook_messages_valid_disposition"),
        "processed_webhook_messages", type_="check")
    op.drop_column("processed_webhook_messages", "disposition")
