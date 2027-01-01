"""Superadmin-only salon provisioning. No runtime, channel or booking mutations."""
import hashlib
import json
from sqlalchemy import select, func, delete
from models import Tenant, Salon, SalonChannel, WhatsAppChannel, Appointment, ConversationSession, OutboundMessage
from core.platform_lifecycle_lock import lifecycle_try_exclusive
from models.platform_event import PlatformEvent
from repositories.postgres.tenant_repository import TenantRepository
from repositories.postgres.salon_repository import SalonRepository
from services.auth.authorization_service import AuthorizationService
from services.auth.account_service import _lock_actor
from core.webhook_security import db_safe_text

REGIONS = {'BA': ('BAM', 'Europe/Sarajevo'), 'HR': ('EUR', 'Europe/Zagreb')}


class PlatformConflict(Exception):
    pass


class LifecycleConflict(PlatformConflict):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class PlatformNotFound(Exception):
    pass


def clean_text(value, limit, optional=False):
    if optional and value is None:
        return None
    if not isinstance(value, str) or not db_safe_text(value):
        raise ValueError('Invalid text')
    value = ' '.join(value.split())
    if len(value) > limit or (not value and not optional):
        raise ValueError('Invalid text length')
    return value or None


def clean_salon(data):
    return dict(name=clean_text(data['name'], 150), city=clean_text(data['city'], 100),
                address=clean_text(data.get('address'), 255, optional=True))


def region(country):
    if country not in REGIONS:
        raise ValueError('Unsupported country')
    currency, timezone = REGIONS[country]
    return dict(country=country, currency=currency, timezone=timezone)


def salon_snapshot(salon):
    value = dict(id=str(salon.id), tenant_id=str(salon.tenant_id), name=salon.name,
                 city=salon.city, address=salon.address, country=salon.country,
                 currency=salon.currency, timezone=salon.timezone, is_active=salon.is_active)
    value['version'] = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    return value


def tenant_snapshot(tenant):
    value = dict(id=str(tenant.id), name=tenant.name, status=tenant.status)
    value['version'] = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    return value


def audit(session, actor, entity_type, entity_id, action):
    session.add(PlatformEvent(actor_id=actor.user_id, entity_type=entity_type,
                              entity_id=entity_id, action=action))


class PlatformSalonService:
    def __init__(self, factory):
        self.factory = factory

    def list_all(self, token):
        with self.factory() as session:
            AuthorizationService(session, token).require_superadmin()
            tenants = [tenant_snapshot(t) for t in TenantRepository(session).list_all(active_only=False)]
            salons = []
            for s, t in session.execute(select(Salon, Tenant).join(Tenant, Tenant.id == Salon.tenant_id)
                                        .order_by(Tenant.name, Salon.name, Salon.id)):
                salons.append(dict(salon_snapshot(s), tenant_name=t.name, tenant_status=t.status, channels=[]))
            by_id = {s['id']: s for s in salons}
            for link, channel in session.execute(select(SalonChannel, WhatsAppChannel)
                    .join(WhatsAppChannel, WhatsAppChannel.id == SalonChannel.channel_id)
                    .where(SalonChannel.is_active.is_(True)).order_by(WhatsAppChannel.name)):
                if str(link.salon_id) in by_id:
                    by_id[str(link.salon_id)]['channels'].append(dict(id=str(channel.id), name=channel.name,
                        type=channel.channel_type, status=channel.status))
            return dict(tenants=tenants, salons=salons)

    def create(self, token, data, tenant_id=None):
        fields = dict(clean_salon(data), **region(data['country']))
        if (tenant_id is None) == (data.get('tenant_name') is None):
            raise ValueError('Select existing or create new tenant')
        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_superadmin()
            if tenant_id is None:
                tenant = TenantRepository(session).create(name=clean_text(data['tenant_name'], 150))
                audit(session, actor, 'tenant', tenant.id, 'created')
            else:
                tenant = session.get(Tenant, tenant_id, with_for_update=True)
                if tenant is None:
                    raise PlatformNotFound()
                if tenant.status != 'active':
                    raise PlatformConflict('Tenant is not active')
            salon = SalonRepository(session).create(tenant_id=tenant.id, **fields)
            audit(session, actor, 'salon', salon.id, 'created')
            session.flush()
            return salon_snapshot(salon)

    def update(self, token, salon_id, data):
        fields = clean_salon(data)
        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_superadmin()
            salon = session.scalar(select(Salon).where(Salon.id == salon_id)
                                   .with_for_update(of=Salon, key_share=True))
            if salon is None:
                raise PlatformNotFound()
            if salon_snapshot(salon)['version'] != data['version']:
                raise PlatformConflict('Salon changed; reload')
            for field, value in fields.items():
                setattr(salon, field, value)
            audit(session, actor, 'salon', salon.id, 'updated')
            session.flush()
            return salon_snapshot(salon)

    @staticmethod
    def _exclusive(session, kind, entity_id):
        if not lifecycle_try_exclusive(session, kind, entity_id):
            raise LifecycleConflict('scope_busy')

    def _guard_transition(self, session, salon_ids, *, disabling):
        if not salon_ids:
            return
        # All inbound and reminder enqueues acquire a shared channel lock.
        # No channel status or other salon data is changed here.
        channels = list(session.scalars(select(SalonChannel.channel_id).where(
            SalonChannel.salon_id.in_(salon_ids), SalonChannel.is_active.is_(True)
        ).distinct().order_by(SalonChannel.channel_id)))
        for channel_id in channels:
            self._exclusive(session, 'channel', channel_id)
        if disabling:
            if session.scalar(select(Appointment.id).where(
                Appointment.salon_id.in_(salon_ids), Appointment.status == 'confirmed',
                Appointment.ends_at > func.clock_timestamp()).limit(1)) is not None:
                raise LifecycleConflict('upcoming_appointments')
        if channels and session.scalar(select(OutboundMessage.id).where(
                OutboundMessage.channel_id.in_(channels),
                OutboundMessage.status.in_(('pending', 'sending'))).limit(1)) is not None:
            # Generic messages are channel-scoped; do not guess their salon,
            # cancel another salon's messages, or change an in-flight outcome.
            raise LifecycleConflict('channel_outbox_busy')
        # Reset only conversations explicitly assigned to affected salons.
        # Keep preferences, booking history, memberships and channel links.
        session.execute(delete(ConversationSession).where(ConversationSession.salon_id.in_(salon_ids)))

    def set_salon_status(self, token, salon_id, data):
        if data['status'] not in ('active', 'inactive'):
            raise ValueError('Invalid salon status')
        desired = data['status'] == 'active'
        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_superadmin()
            tenant_id = session.scalar(select(Salon.tenant_id).where(Salon.id == salon_id))
            if tenant_id is None:
                raise PlatformNotFound()
            self._exclusive(session, 'tenant', tenant_id)
            tenant = session.scalar(select(Tenant).where(Tenant.id == tenant_id)
                                    .with_for_update(key_share=True))
            salon = session.scalar(select(Salon).where(Salon.id == salon_id, Salon.tenant_id == tenant_id)
                                   .with_for_update(key_share=True))
            if salon is None or tenant is None:
                raise PlatformNotFound()
            if salon_snapshot(salon)['version'] != data['version']:
                raise PlatformConflict('Salon changed; reload')
            if desired and tenant.status != 'active':
                raise LifecycleConflict('tenant_inactive')
            if salon.is_active == desired:
                return salon_snapshot(salon)
            self._guard_transition(session, [salon.id], disabling=not desired)
            salon.is_active = desired
            audit(session, actor, 'salon', salon.id, 'activated' if desired else 'deactivated')
            session.flush()
            return salon_snapshot(salon)

    def set_tenant_status(self, token, tenant_id, data):
        desired = data['status']
        if desired not in ('active', 'inactive', 'suspended'):
            raise ValueError('Invalid tenant status')
        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_superadmin()
            self._exclusive(session, 'tenant', tenant_id)
            # FOR UPDATE also serializes existing-tenant salon provisioning.
            tenant = session.get(Tenant, tenant_id, with_for_update=True)
            if tenant is None:
                raise PlatformNotFound()
            if tenant_snapshot(tenant)['version'] != data['version']:
                raise PlatformConflict('Tenant changed; reload')
            if desired == tenant.status:
                return tenant_snapshot(tenant)
            salon_ids = list(session.scalars(select(Salon.id).where(Salon.tenant_id == tenant_id)
                                             .order_by(Salon.id)))
            self._guard_transition(session, salon_ids, disabling=desired != 'active')
            tenant.status = desired
            audit(session, actor, 'tenant', tenant.id, 'status_' + desired)
            session.flush()
            return tenant_snapshot(tenant)
