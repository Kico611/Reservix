"""Add durable channel-scoped sending and lookup circuit breaker."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_circuit_01"
down_revision = "rsvx_reconcile_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "channel_circuits",
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("blocked_until", sa.DateTime(timezone=True)),
        sa.Column("reason", sa.String(100), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.clock_timestamp()),
        sa.PrimaryKeyConstraint("channel_id", name=op.f("pk_channel_circuits")),
        sa.ForeignKeyConstraint(["channel_id"], ["whatsapp_channels.id"],
            ondelete="CASCADE", name=op.f("fk_channel_circuits_channel_id_whatsapp_channels")),
    )


def downgrade():
    op.drop_table("channel_circuits")
