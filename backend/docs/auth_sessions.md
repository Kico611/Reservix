# Local browser authentication

- POST `/api/auth/login` JSON email/password; returns safe user profile and sets an opaque 256-bit cookie.
- GET `/api/auth/me`: active account and current effective owner/employee memberships; no authorization grant is made from client input.
- POST `/api/auth/logout`: deletes the presented session; clears cookie. Both POST routes require exact allowed Origin.
- 12-hour absolute expiry (no refresh token), HttpOnly, SameSite=Strict, Secure by default. Local HTTP only: set `RESERVIX_AUTH_COOKIE_SECURE=0`, use the same loopback hostname in frontend/backend, configure `RESERVIX_AUTH_ORIGINS` and CORS_ORIGINS. Production HTTPS, same-origin reverse proxy, explicit origins; never disable Secure there.
- Fixed-minute shared budgets: 60 global and 5 per canonical email. Two simultaneous Argon2 operations per process, overload gets 503. Generic login rejection; no password/body echo. Configure edge rate limits before public deployment; shared global budget may be exhausted by abusive traffic.
- Token stored only as SHA-256 digest; deactivation deletes all sessions. Password reset/provisioning for existing accounts, global expired-session maintenance, role constraint removal, permission guards, audit and admin APIs are subsequent phases. Do not expose admin routes before authorization is implemented.
- Local bootstrap: `python -m scripts.create_local_superadmin`, only local reservix_dev, refuses existing email. No automatic promotion or change to existing accounts.
- This migration is additive on the local account foundation. The legacy frontend is not connected yet. No Firebase runtime dependency is added.

See `auth_roles.md` for the optional remembered session and three-role authorization policy. The 12-hour policy above applies by default and always for superadmins.
