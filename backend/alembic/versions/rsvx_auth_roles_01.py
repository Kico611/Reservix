"""Keep owner and employee memberships; superadmin remains a user flag."""
from alembic import op

revision = 'rsvx_auth_roles_01'
down_revision = 'rsvx_auth_sessions_01'
branch_labels = None
depends_on = None

SCOPE = """(role = 'owner' AND salon_id IS NULL AND employee_id IS NULL)
OR (role = 'employee' AND salon_id IS NOT NULL AND employee_id IS NOT NULL)"""


def replace_checks(roles, scope):
    for name in ('ck_memberships_valid_membership_role', 'ck_memberships_valid_membership_scope'):
        op.drop_constraint(op.f(name), 'memberships', type_='check')
    op.create_check_constraint(op.f('ck_memberships_valid_membership_role'), 'memberships', roles)
    op.create_check_constraint(op.f('ck_memberships_valid_membership_scope'), 'memberships', scope)


def upgrade():
    op.execute('LOCK TABLE memberships IN ACCESS EXCLUSIVE MODE')
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM memberships WHERE role = 'admin') THEN
            RAISE EXCEPTION 'Legacy admin memberships exist; review and explicitly resolve them before migration';
        END IF;
    END $$""")
    replace_checks("role IN ('owner', 'employee')", SCOPE)


def downgrade():
    replace_checks("role IN ('owner', 'admin', 'employee')", SCOPE +
        " OR (role = 'admin' AND salon_id IS NOT NULL AND employee_id IS NULL)")
    # Older code does not know the long-session policy. Revoke those sessions.
    op.execute("DELETE FROM auth_sessions WHERE expires_at > created_at + interval '12 hours'")
