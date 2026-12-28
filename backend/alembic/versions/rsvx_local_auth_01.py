"""Remove external auth identifier and add local password storage.

Preserve user IDs, memberships, roles and active status. Existing users have
no local password until explicitly provisioned. Take a DB backup first.
"""
from alembic import op
import sqlalchemy as sa

revision = "rsvx_local_auth_01"
down_revision = "rsvx_sql_review_01"
branch_labels = None
depends_on = None


def upgrade():
    # Refuse ambiguous identities rather than merging or deleting accounts.
    # ACCESS EXCLUSIVE prevents a concurrent write between preflight and DDL.
    op.execute("LOCK TABLE users IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT lower(btrim(email)) FROM users
            WHERE email IS NOT NULL AND btrim(email) <> ''
            GROUP BY lower(btrim(email)) HAVING count(*) > 1) THEN
            RAISE EXCEPTION 'Duplicate normalized account emails; resolve manually before migration';
        END IF;
    END $$""")
    op.execute("UPDATE users SET email = NULLIF(lower(btrim(email)), '') WHERE email IS NOT NULL")
    op.add_column("users", sa.Column("password_hash", sa.String(255), nullable=True))
    op.create_unique_constraint("uq_users_email", "users", ["email"])
    op.create_check_constraint(op.f("ck_users_canonical_email"), "users",
        "email IS NULL OR (email = lower(btrim(email)) AND length(email) > 0)")
    op.create_check_constraint(op.f("ck_users_password_requires_email"), "users",
        "password_hash IS NULL OR email IS NOT NULL")
    op.drop_constraint("uq_users_firebase_uid", "users", type_="unique")
    op.drop_constraint(op.f("ck_users_valid_firebase_uid"), "users", type_="check")
    op.drop_column("users", "firebase_uid")


def downgrade():
    # The removed external identifiers cannot be recovered from local accounts.
    raise RuntimeError("Irreversible auth migration: restore the pre-upgrade database backup")
