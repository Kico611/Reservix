"""Persist health-owned channel incidents and recovery evidence."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_recovery_01"
down_revision = "rsvx_outbox_expiry_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("channel_health_incidents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("initial_reason", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(100), nullable=False),
        sa.Column("intervention_required", sa.Boolean(), nullable=False),
        sa.Column("success_streak", sa.Integer(), nullable=False),
        sa.Column("cooldown_until", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_health_incidents")),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"], ondelete="CASCADE",
            name=op.f("fk_channel_health_incidents_channel_id_whatsapp_channels")),
        sa.CheckConstraint("success_streak BETWEEN 0 AND 2", name=op.f("ck_channel_health_incidents_valid_streak")),
        sa.CheckConstraint("closed_at IS NULL OR closed_at >= opened_at", name=op.f("ck_channel_health_incidents_valid_interval")),
    )
    op.create_index("uq_channel_health_incidents_open", "channel_health_incidents", ["channel_id"],
                    unique=True, postgresql_where=sa.text("closed_at IS NULL"))


def downgrade():
    # Do not silently remove a sending hold or incident history.
    raise RuntimeError("Recovery migration is forward-only; review incidents before manual rollback")
