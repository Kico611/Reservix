"""Durable per-minute admission budgets and ignored outcome."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_rate_limit_01"
down_revision = "rsvx_inbound_fresh_01"
branch_labels = None
depends_on = None

OLD = "disposition IN ('processed', 'stale', 'future_timestamp', 'out_of_order', 'invalid_timestamp')"
NEW = OLD[:-1] + ", 'rate_limited')"

def upgrade():
    op.create_table("rate_limit_buckets",
        sa.Column("scope", sa.String(24), nullable=False),
        sa.Column("subject", sa.String(110), nullable=False),
        sa.Column("channel_id", sa.Uuid(), nullable=True),
        sa.Column("window_start", sa.BigInteger(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("scope", "subject", name=op.f("pk_rate_limit_buckets")),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"], ondelete="CASCADE",
            name=op.f("fk_rate_limit_buckets_channel_id_whatsapp_channels")),
        sa.CheckConstraint("scope IN ('inbound_channel', 'inbound_sender', 'outbound_channel', 'outbound_provider')", name=op.f("ck_rate_limit_buckets_valid_scope")),
        sa.CheckConstraint("(scope = 'outbound_provider' AND channel_id IS NULL) OR (scope <> 'outbound_provider' AND channel_id IS NOT NULL)", name=op.f("ck_rate_limit_buckets_valid_channel")),
        sa.CheckConstraint("used >= 0", name=op.f("ck_rate_limit_buckets_nonnegative_used")))
    op.create_index("ix_rate_limit_buckets_channel_id", "rate_limit_buckets", ["channel_id"])
    op.create_index("ix_rate_limit_buckets_window_start", "rate_limit_buckets", ["window_start"])
    op.drop_constraint(op.f("ck_processed_webhook_messages_valid_disposition"), "processed_webhook_messages", type_="check")
    op.create_check_constraint(op.f("ck_processed_webhook_messages_valid_disposition"), "processed_webhook_messages", NEW)

def downgrade():
    # Refuse a lossy downgrade if ignored rate-limited outcomes exist.
    op.drop_constraint(op.f("ck_processed_webhook_messages_valid_disposition"), "processed_webhook_messages", type_="check")
    op.create_check_constraint(op.f("ck_processed_webhook_messages_valid_disposition"), "processed_webhook_messages", OLD)
    op.drop_table("rate_limit_buckets")
