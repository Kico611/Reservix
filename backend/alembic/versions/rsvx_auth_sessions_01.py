"""Revocable local browser sessions and shared login admission budgets."""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_auth_sessions_01"
down_revision = "rsvx_local_auth_01"
branch_labels = None
depends_on = None

OLD_SCOPE = "scope IN ('inbound_channel', 'inbound_sender', 'outbound_channel', 'outbound_provider')"
NEW_SCOPE = OLD_SCOPE[:-1] + ", 'auth_login_global', 'auth_login_email')"
OLD_CHANNEL = "(scope = 'outbound_provider' AND channel_id IS NULL) OR (scope <> 'outbound_provider' AND channel_id IS NOT NULL)"
NEW_CHANNEL = "(scope IN ('outbound_provider', 'auth_login_global', 'auth_login_email') AND channel_id IS NULL) OR (scope NOT IN ('outbound_provider', 'auth_login_global', 'auth_login_email') AND channel_id IS NOT NULL)"


def replace_checks(scope, channel):
    for name, condition in (("valid_scope", scope), ("valid_channel", channel)):
        name = op.f("ck_rate_limit_buckets_" + name)
        op.drop_constraint(name, "rate_limit_buckets", type_="check")
        op.create_check_constraint(name, "rate_limit_buckets", condition)


def upgrade():
    op.create_table("auth_sessions",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_auth_sessions_valid_expiry")))
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])
    replace_checks(NEW_SCOPE, NEW_CHANNEL)


def downgrade():
    op.execute("DELETE FROM rate_limit_buckets WHERE scope IN ('auth_login_global', 'auth_login_email')")
    replace_checks(OLD_SCOPE, OLD_CHANNEL)
    op.drop_table("auth_sessions")
