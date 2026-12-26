"""Durable scheduling and lease for health checks."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_health_schedule_01"
down_revision = "rsvx_health_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("channel_health_schedules",
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claim_token", sa.Uuid()),
        sa.PrimaryKeyConstraint("channel_id", name=op.f("pk_channel_health_schedules")),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"], ondelete="CASCADE",
            name=op.f("fk_channel_health_schedules_channel_id_whatsapp_channels")))


def downgrade():
    op.drop_table("channel_health_schedules")
