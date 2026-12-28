"""Track bounded cleanup of expired authentication records."""
from alembic import op
import sqlalchemy as sa
revision = 'rsvx_auth_cleanup_01'
down_revision = 'rsvx_auth_accounts_01'
branch_labels = None
depends_on = None


def upgrade():
    for name in ('auth_sessions_deleted', 'password_setups_deleted'):
        op.add_column('database_maintenance_state', sa.Column(name, sa.Integer(), nullable=False, server_default=sa.text('0')))
    op.create_check_constraint(op.f('ck_database_maintenance_state_nonnegative_auth_counts'),
        'database_maintenance_state', 'auth_sessions_deleted >= 0 AND password_setups_deleted >= 0')


def downgrade():
    op.drop_constraint(op.f('ck_database_maintenance_state_nonnegative_auth_counts'), 'database_maintenance_state', type_='check')
    op.drop_column('database_maintenance_state', 'password_setups_deleted')
    op.drop_column('database_maintenance_state', 'auth_sessions_deleted')
