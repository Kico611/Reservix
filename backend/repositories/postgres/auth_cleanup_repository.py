"""Delete expired credentials in bounded batches. No commits or audit deletion."""
from sqlalchemy import delete, select
from core.maintenance_policy import BATCH_SIZE, validate_batch
from models.auth_session import AuthSession
from models.auth_account import PasswordSetup


class AuthCleanupRepository:
    def __init__(self, session):
        self.session = session

    def _delete_expired(self, model, key, *, now, limit, user_id):
        validate_batch(limit)
        if now.utcoffset() is None:
            raise ValueError('Timezone-aware database clock required')
        stmt = select(key).where(model.expires_at <= now)
        if user_id is not None:
            stmt = stmt.where(model.user_id == user_id)
        stmt = stmt.order_by(model.expires_at, key).limit(limit).with_for_update(skip_locked=True, of=model)
        keys = list(self.session.scalars(stmt))
        if not keys:
            return 0
        result = self.session.execute(delete(model).where(key.in_(keys), model.expires_at <= now)
            .returning(key).execution_options(synchronize_session=False))
        return len(result.scalars().all())

    def delete_sessions(self, *, now, limit=BATCH_SIZE, user_id=None):
        return self._delete_expired(AuthSession, AuthSession.token_digest, now=now, limit=limit, user_id=user_id)

    def delete_setups(self, *, now, limit=BATCH_SIZE, user_id=None):
        return self._delete_expired(PasswordSetup, PasswordSetup.user_id, now=now, limit=limit, user_id=user_id)
