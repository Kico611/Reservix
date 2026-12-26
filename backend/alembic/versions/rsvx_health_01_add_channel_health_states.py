"""Persist latest channel health observation."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_health_01"
down_revision = "rsvx_circuit_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "channel_health_states",
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("http_status", sa.Integer()),
        sa.Column("last_error_code", sa.String(100)),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_failure_at", sa.DateTime(timezone=True)),
        sa.Column("unhealthy_since", sa.DateTime(timezone=True)),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("channel_id", name=op.f("pk_channel_health_states")),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"], ondelete="CASCADE", name=op.f("fk_channel_health_states_channel_id_whatsapp_channels")),
        sa.CheckConstraint("status IN ('AUTH','INIT','LAUNCH','QR','STOP','SYNC_ERROR','UNKNOWN')", name=op.f("ck_channel_health_states_valid_status")),
        sa.CheckConstraint("consecutive_failures >= 0", name=op.f("ck_channel_health_states_valid_failures")),
        sa.CheckConstraint("http_status IS NULL OR http_status BETWEEN 100 AND 599", name=op.f("ck_channel_health_states_valid_http_status")),
    )


def downgrade():
    op.drop_table("channel_health_states")
