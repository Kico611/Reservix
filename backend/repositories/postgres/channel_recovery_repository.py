"""Health-owned hold lifecycle. Caller serializes on the channel row and owns transaction."""
from sqlalchemy import select
from core.channel_recovery_policy import (
    ESCALATION_AGE, RECOVERY_CHECK_INTERVAL, RECOVERY_SUCCESSES, failure_policy,
)
from models.channel_health_incident import ChannelHealthIncident as Incident


class ChannelRecoveryRepository:
    def __init__(self, session):
        self.session = session

    @staticmethod
    def blocked(channel_id):
        return select(Incident.id).where(Incident.channel_id == channel_id,
                                         Incident.closed_at.is_(None)).exists()

    def current(self, channel_id):
        return self.session.scalar(select(Incident).where(Incident.channel_id == channel_id,
            Incident.closed_at.is_(None)).with_for_update().execution_options(populate_existing=True))

    def observe(self, channel_id, observation, *, consecutive_failures, now, default_interval):
        """Called only after a fresh accepted health observation; returns next poll interval."""
        incident = self.current(channel_id)
        ok = observation.authorized and observation.http_status == 200
        if ok:
            if incident is None:
                return default_interval
            if incident.cooldown_until is not None and now < incident.cooldown_until:
                return incident.cooldown_until - now
            incident.success_streak += 1
            if incident.success_streak >= RECOVERY_SUCCESSES:
                incident.closed_at = now
                return default_interval
            return RECOVERY_CHECK_INTERVAL
        hold, intervention, reason, cooldown = failure_policy(observation, consecutive_failures)
        if incident is None:
            if not hold:
                return default_interval
            incident = Incident(channel_id=channel_id, opened_at=now, initial_reason=reason,
                reason=reason, intervention_required=intervention, success_streak=0)
            self.session.add(incident)
        else:
            incident.reason = reason
            incident.success_streak = 0
            incident.intervention_required = (incident.intervention_required or intervention
                                               or now - incident.opened_at >= ESCALATION_AGE)
        if cooldown is not None:
            until = now + cooldown
            incident.cooldown_until = max(incident.cooldown_until or until, until)
        if incident.cooldown_until is not None and now < incident.cooldown_until:
            return max(default_interval, incident.cooldown_until - now)
        return default_interval
