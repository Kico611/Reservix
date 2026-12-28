"""Single-use password setup and account security audit."""
from alembic import op
import sqlalchemy as sa

revision = 'rsvx_auth_accounts_01'
down_revision = 'rsvx_auth_roles_01'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('password_setups',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('token_digest', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('user_id', name=op.f('pk_password_setups')),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE', name=op.f('fk_password_setups_user_id_users')),
        sa.UniqueConstraint('token_digest', name=op.f('uq_password_setups_token_digest')),
        sa.CheckConstraint('expires_at > created_at', name=op.f('ck_password_setups_valid_expiry')))
    op.create_index('ix_password_setups_expires_at', 'password_setups', ['expires_at'])
    op.create_table('auth_account_events',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=False),
        sa.Column('target_id', sa.Uuid(), nullable=False),
        sa.Column('action', sa.String(32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_auth_account_events')),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ondelete='RESTRICT', name=op.f('fk_auth_account_events_actor_id_users')),
        sa.ForeignKeyConstraint(['target_id'], ['users.id'], ondelete='RESTRICT', name=op.f('fk_auth_account_events_target_id_users')),
        sa.CheckConstraint("action IN ('account_created','reset_issued','password_set','password_changed','sessions_revoked')", name=op.f('ck_auth_account_events_valid_action')))
    op.create_index('ix_auth_account_events_target_created', 'auth_account_events', ['target_id', 'created_at'])


def downgrade():
    # Never silently discard security audit history or outstanding setup codes.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM auth_account_events) OR EXISTS (SELECT 1 FROM password_setups) THEN
            RAISE EXCEPTION 'Account security records exist; restore a reviewed backup instead';
        END IF;
    END $$""")
    op.drop_table('auth_account_events')
    op.drop_table('password_setups')
