# Local authentication foundation

The new backend has local account identities in `users.email` and optional
Argon2id `password_hash`. The account UUID, `memberships` and existing flags
are unchanged. New accounts require a canonical email; migrated accounts without
an email remain stored but cannot be used for password login. Existing accounts
have no password hash; no passwords are generated or imported automatically.

This phase does not expose login, logout, provisioning or token endpoints.
Do not expose the password hash in any response or logs. Future login must use
bounded password verification concurrency, generic errors, rate limiting,
secure session/token handling, account activation and server-side scope checks.
The old React frontend remains disconnected from v2 until replaced.

Before upgrading: back up the local DB; resolve duplicate normalized emails if
migration refuses. No automatic merge/deletion. The removed external identifiers
are not recoverable through Alembic downgrade: restore the backup if necessary.
Historical migrations remain untouched. Remove the unused credential environment
entry and move the old credential file out of the v2 worktree if present; do not
delete a credential still used by production. Ignore rules for credentials remain.
