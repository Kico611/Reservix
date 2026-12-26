"""Operational monitoring and deduplicated alert history."""
from alembic import op
import sqlalchemy as sa

revision = 'rsvx_monitor_01'
down_revision = 'rsvx_maintenance_01'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('operational_alerts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('scope', sa.String(36), nullable=False),
        sa.Column('channel_id', sa.Uuid()),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('severity', sa.String(8), nullable=False),
        sa.Column('intervention_required', sa.Boolean(), nullable=False),
        sa.Column('metric', sa.BigInteger(), nullable=False),
        sa.Column('observation_count', sa.BigInteger(), nullable=False),
        sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('resolved_at', sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_operational_alerts')),
        sa.ForeignKeyConstraint(['channel_id'], ['whatsapp_channels.id'], ondelete='CASCADE', name=op.f('fk_operational_alerts_channel_id_whatsapp_channels')),
        sa.CheckConstraint("severity IN ('warning','critical')", name=op.f('ck_operational_alerts_valid_severity')),
        sa.CheckConstraint('metric >= 0 AND observation_count >= 1', name=op.f('ck_operational_alerts_valid_counts')),
        sa.CheckConstraint('last_seen_at >= opened_at AND (resolved_at IS NULL OR resolved_at >= last_seen_at)', name=op.f('ck_operational_alerts_valid_times')),
        sa.CheckConstraint("(channel_id IS NULL AND scope = 'database') OR (channel_id IS NOT NULL AND scope = CAST(channel_id AS text))", name=op.f('ck_operational_alerts_valid_scope')))
    op.create_index('uq_operational_alerts_open', 'operational_alerts', ['scope','code'], unique=True, postgresql_where=sa.text('resolved_at IS NULL'))
    op.create_index('ix_operational_alerts_channel_id', 'operational_alerts', ['channel_id'])
    op.create_table('operational_monitor_state',
        sa.Column('id', sa.Integer(), nullable=False, autoincrement=False),
        sa.Column('last_run_at', sa.DateTime(timezone=True)),
        sa.Column('run_count', sa.BigInteger(), nullable=False, server_default=sa.text('0')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_operational_monitor_state')),
        sa.CheckConstraint('id = 1', name=op.f('ck_operational_monitor_state_singleton')),
        sa.CheckConstraint('run_count >= 0', name=op.f('ck_operational_monitor_state_valid_count')))
    op.execute(sa.text('INSERT INTO operational_monitor_state (id) VALUES (1)'))


def downgrade():
    op.drop_table('operational_monitor_state')
    op.drop_table('operational_alerts')
