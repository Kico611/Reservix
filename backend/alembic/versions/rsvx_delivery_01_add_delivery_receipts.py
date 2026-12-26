"""Add delivery evidence without changing the existing outbox status machine."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_delivery_01"
down_revision = "rsvx_reminders_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "delivery_receipts",
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("provider_message_id", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True),
                  server_default=sa.func.clock_timestamp(), nullable=False),
        sa.CheckConstraint("status IN ('accepted', 'sent', 'delivered', 'read', 'failed')",
                           name=op.f("ck_delivery_receipts_valid_status")),
        sa.CheckConstraint("length(btrim(provider_message_id)) > 0",
                           name=op.f("ck_delivery_receipts_message_id_not_empty")),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"],
                                name=op.f("fk_delivery_receipts_channel_id_whatsapp_channels"),
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("channel_id", "provider_message_id", "status",
                                name=op.f("pk_delivery_receipts")),
    )
    op.create_index("ix_delivery_receipts_observed_at", "delivery_receipts", ["observed_at"])


def downgrade():
    op.drop_index("ix_delivery_receipts_observed_at", table_name="delivery_receipts")
    op.drop_table("delivery_receipts")
