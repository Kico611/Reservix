"""Audit platform provisioning without storing credentials or personal payloads."""
from alembic import op
import sqlalchemy as sa
revision = 'rsvx_platform_events_01'
down_revision = 'rsvx_service_archive_01'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('platform_events',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=False),
        sa.Column('entity_type', sa.String(32), nullable=False),
        sa.Column('entity_id', sa.Uuid(), nullable=False),
        sa.Column('action', sa.String(40), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_platform_events')),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ondelete='RESTRICT', name=op.f('fk_platform_events_actor_id_users')))
    op.create_index('ix_platform_events_created_at', 'platform_events', ['created_at'])


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM platform_events) THEN RAISE EXCEPTION 'Platform audit events exist; preserve audit history before downgrade'; END IF; END $$""")
    op.drop_table('platform_events')
