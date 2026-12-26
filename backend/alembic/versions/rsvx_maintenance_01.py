"""Persist the bounded database maintenance checkpoint."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_maintenance_01"
down_revision = "rsvx_rate_limit_01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("database_maintenance_state",
        sa.Column("id", sa.Integer(), nullable=False, autoincrement=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("clock_timestamp()")),
        sa.Column("last_run_at", sa.DateTime(timezone=True)),
        sa.Column("run_count", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("sessions_deleted", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("buckets_deleted", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("messages_expired", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_database_maintenance_state")),
        sa.CheckConstraint("id = 1", name=op.f("ck_database_maintenance_state_singleton")),
        sa.CheckConstraint("run_count >= 0 AND sessions_deleted >= 0 AND buckets_deleted >= 0 AND messages_expired >= 0",
            name=op.f("ck_database_maintenance_state_nonnegative_counts")))
    op.execute(sa.text("INSERT INTO database_maintenance_state (id) VALUES (1)"))


def downgrade():
    # This drops only the checkpoint; it cannot restore previously deleted data.
    op.drop_table("database_maintenance_state")
