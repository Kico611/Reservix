"""Persist automatic delivery lookup attempts and cooldowns."""
from alembic import op
import sqlalchemy as sa

revision = 'rsvx_reconcile_01'
down_revision = 'rsvx_delivery_01'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('delivery_reconciliation_jobs',
        sa.Column('outbox_id', sa.BigInteger(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('next_check_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('pause_until', sa.DateTime(timezone=True)),
        sa.Column('last_error_code', sa.String(100)),
        sa.PrimaryKeyConstraint('outbox_id', name=op.f('pk_delivery_reconciliation_jobs')),
        sa.ForeignKeyConstraint(['outbox_id'], ['outbound_messages.id'], ondelete='CASCADE', name=op.f('fk_delivery_reconciliation_jobs_outbox_id_outbound_messages')),
        sa.CheckConstraint('attempts BETWEEN 1 AND 3', name=op.f('ck_delivery_reconciliation_jobs_valid_attempts')),
    )
    op.create_index('ix_delivery_reconciliation_jobs_last_attempt', 'delivery_reconciliation_jobs', ['last_attempt_at'])
    op.create_index('ix_delivery_reconciliation_jobs_pause', 'delivery_reconciliation_jobs', ['pause_until'])


def downgrade():
    op.drop_table('delivery_reconciliation_jobs')
