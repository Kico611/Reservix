"""Platform channel directory and first-time salon assignment.
Supports inactive provisioning; no provider secrets, activation or runtime mutations here.
"""
from uuid import UUID, uuid4
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from models import Salon, Tenant, SalonChannel, OutboundMessage, WhatsAppChannel
from core.platform_channel_policy import validate_channel_draft, channel_setup_names
from core.platform_channel_status import channel_version
from repositories.postgres.channel_repository import ChannelRepository
from services.auth.authorization_service import AuthorizationService
from services.auth.account_service import _lock_actor
from core.platform_lifecycle_lock import lifecycle_try_exclusive
from services.postgres.admin.platform_salons import PlatformNotFound, LifecycleConflict, audit


class PlatformChannelService:
    def __init__(self, factory):
        self.factory = factory

    def list_all(self, token, *, runtime=None):
        with self.factory() as session:
            AuthorizationService(session, token).require_superadmin()
            channel_rows = ChannelRepository(session).list_all(active_only=False)
            channels = [dict(id=str(c.id), name=c.name, phone_number=c.phone_number,
                             provider=c.provider, channel_type=c.channel_type, status=c.status,
                             salons=[], previously_assigned=False, version=channel_version(c)) for c in channel_rows]
            by_id = {c['id']: c for c in channels}
            for c in channel_rows:
                setup = channel_setup_names(c.id)
                if c.status == 'inactive' and c.credential_ref == 'env:' + setup['token_env']:
                    by_id[str(c.id)]['setup'] = setup
            linked = set(session.scalars(select(SalonChannel.salon_id).distinct()))
            for link, salon, tenant in session.execute(select(SalonChannel, Salon, Tenant)
                    .join(Salon, Salon.id == SalonChannel.salon_id)
                    .join(Tenant, Tenant.id == Salon.tenant_id)
                    .where(SalonChannel.is_active.is_(True))
                    .order_by(Salon.name, Salon.id)):
                by_id[str(link.channel_id)]['salons'].append(dict(id=str(salon.id), name=salon.name,
                    tenant_name=tenant.name, city=salon.city, available=salon.is_active and tenant.status == 'active'))
            for channel_id in session.scalars(select(SalonChannel.channel_id).distinct()):
                by_id[str(channel_id)]['previously_assigned'] = True
            available = [dict(id=str(s.id), name=s.name, city=s.city, tenant_name=t.name)
                         for s,t in session.execute(select(Salon,Tenant).join(Tenant,Tenant.id==Salon.tenant_id)
                         .where(Salon.is_active.is_(True), Tenant.status=='active').order_by(Salon.name, Salon.id))
                         if s.id not in linked]
            # Only never-used drafts expose the edit/delete actions and their provider ID.
            for c in channel_rows:
                row = by_id[str(c.id)]
                row['draft_editable'] = self._unused_draft(session, c)
                if row['draft_editable']:
                    row['draft_provider_id'] = c.provider_channel_id
            if runtime is not None:
                for channel in channels:
                    channel["runtime"] = runtime.get(channel["id"])
            return dict(channels=channels, available_salons=available)

    def create_draft(self, token, *, name, phone_number, provider_channel_id, channel_type):
        try:
            with self.factory.begin() as session:
                actor = _lock_actor(session, token).require_superadmin()
                name, phone_number, provider_channel_id, channel_type = validate_channel_draft(
                    name, phone_number, provider_channel_id, channel_type)
                # Serialize platform provisioning, including duplicate phone checks.
                # UUID zero is reserved here as the provisioning lock scope.
                if not lifecycle_try_exclusive(session, 'channel', UUID(int=0)):
                    raise LifecycleConflict('scope_busy')
                repo = ChannelRepository(session)
                if repo.get_by_provider_id('whapi', provider_channel_id) is not None:
                    raise LifecycleConflict('duplicate_provider_id')
                if session.scalar(select(WhatsAppChannel.id).where(
                        WhatsAppChannel.phone_number == phone_number).limit(1)) is not None:
                    raise LifecycleConflict('duplicate_phone')
                channel_id = uuid4()
                setup = channel_setup_names(channel_id)
                # Never accept credentials or status from the client; nothing is sent.
                channel = WhatsAppChannel(id=channel_id, name=name, provider='whapi',
                    provider_channel_id=provider_channel_id, phone_number=phone_number,
                    credential_ref='env:' + setup['token_env'], channel_type=channel_type,
                    status='inactive')
                session.add(channel)
                session.flush()
                audit(session, actor, 'channel', channel_id, 'channel_created')
                return dict(id=str(channel_id), name=name, phone_number=phone_number,
                    provider='whapi', channel_type=channel_type, status='inactive',
                    salons=[], previously_assigned=False, setup=setup)
        except IntegrityError:
            raise LifecycleConflict('draft_conflict') from None

    def check_configuration(self, token, channel_id):
        from types import SimpleNamespace
        from core.platform_channel_check import CHECK_SLOTS, probe
        def snapshot(session):
            AuthorizationService(session, token).require_superadmin()
            repo = ChannelRepository(session)
            channel = repo.get_by_id(channel_id)
            if channel is None:
                raise PlatformNotFound()
            target = SimpleNamespace(**{key: getattr(channel, key) for key in
                ('id', 'provider', 'provider_channel_id', 'phone_number', 'credential_ref', 'status', 'updated_at')})
            peers = [SimpleNamespace(id=c.id, credential_ref=c.credential_ref)
                     for c in repo.list_all(active_only=False)]
            return target, peers
        with self.factory() as session:
            channel, peers = snapshot(session)
        # Never hold a database transaction or row lock across provider I/O.
        if not CHECK_SLOTS.acquire(blocking=False):
            raise LifecycleConflict('check_busy')
        try:
            result = probe(channel, peers)
        finally:
            CHECK_SLOTS.release()
        with self.factory() as session:
            current, current_peers = snapshot(session)
            if vars(current) != vars(channel) or sorted((x.id,x.credential_ref) for x in peers) != sorted((x.id,x.credential_ref) for x in current_peers):
                raise LifecycleConflict('configuration_changed')
        return result

    def set_status(self, token, channel_id, *, status, version, webhook_confirmed, runtime_allowed):
        from sqlalchemy import func
        from models import Appointment
        from core.platform_channel_status import channel_version, transition_problem
        from core.platform_channel_check import configuration
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        if status not in ('active', 'inactive') or webhook_confirmed not in ('yes','no'):
            raise ValueError('Invalid status transition')

        def validate(channel):
            if channel is None:
                raise PlatformNotFound()
            if channel_version(channel) != version:
                raise LifecycleConflict('channel_changed')
            problem = transition_problem(channel.status, status, runtime_allowed=runtime_allowed,
                                         webhook_confirmed=webhook_confirmed)
            if problem:
                raise LifecycleConflict(problem)
            if channel.provider != 'whapi':
                raise LifecycleConflict('unsupported_transition')

        # Authorization and optimistic snapshot before read-only provider I/O.
        with self.factory() as session:
            AuthorizationService(session, token).require_superadmin()
            channel = ChannelRepository(session).get_by_id(channel_id)
            validate(channel)
            already = channel.status == status
        if status == 'active' and not already:
            result = self.check_configuration(token, channel_id)
            if not result.get('configuration_verified'):
                raise LifecycleConflict('configuration_not_verified')

        def assignments(session):
            return list(session.execute(select(SalonChannel.salon_id, Salon.tenant_id)
                .join(Salon, Salon.id == SalonChannel.salon_id)
                .where(SalonChannel.channel_id == channel_id, SalonChannel.is_active.is_(True))
                .order_by(SalonChannel.salon_id)))

        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_superadmin()
            # Follow tenant -> channel lock order shared by salon lifecycle/linking.
            before = assignments(session)
            for tenant_id in sorted({row.tenant_id for row in before}):
                if not lifecycle_try_exclusive(session, 'tenant', tenant_id):
                    raise LifecycleConflict('scope_busy')
            if not lifecycle_try_exclusive(session, 'channel', channel_id):
                raise LifecycleConflict('scope_busy')
            if before != assignments(session):
                raise LifecycleConflict('scope_busy')
            repo = ChannelRepository(session)
            channel = repo.get_by_id(channel_id, lock=True)
            validate(channel)
            if channel.status == status:
                return dict(id=str(channel_id), status=status, version=version, changed=False)
            if status == 'active':
                # The earlier network check never holds DB locks. Revalidate local
                # credentials and peer independence inside the final transaction.
                if not lifecycle_try_exclusive(session, 'channel', UUID(int=0)):
                    raise LifecycleConflict('scope_busy')
                _, checks = configuration(channel, repo.list_all(active_only=False))
                if any(checks[key] != 'ok' for key in ('token','webhook_secret','independent_credentials')):
                    raise LifecycleConflict('configuration_not_verified')
                if ChannelCircuitRepository(session).is_blocked(channel_id):
                    raise LifecycleConflict('channel_circuit_blocked')
            else:
                salons = [row.salon_id for row in before]
                if salons and session.scalar(select(Appointment.id).where(
                        Appointment.salon_id.in_(salons), Appointment.status == 'confirmed',
                        Appointment.ends_at > func.clock_timestamp()).limit(1)) is not None:
                    raise LifecycleConflict('upcoming_appointments')
            # Protect both directions from old or in-flight messages. Never
            # delete/requeue an ambiguous provider outcome or cancel bookings.
            if session.scalar(select(OutboundMessage.id).where(OutboundMessage.channel_id == channel_id,
                    OutboundMessage.status.in_(('pending','sending'))).limit(1)) is not None:
                raise LifecycleConflict('channel_outbox_busy')
            channel.status = status
            channel.updated_at = session.scalar(select(func.clock_timestamp()))
            audit(session, actor, 'channel', channel_id,
                  'channel_activated' if status == 'active' else 'channel_deactivated')
            session.flush()
            return dict(id=str(channel_id), status=status, version=channel_version(channel), changed=True)

    @staticmethod
    def _unused_draft(session, channel):
        from models.platform_event import PlatformEvent
        if channel.status != 'inactive' or channel.provider != 'whapi':
            return False
        if channel.credential_ref != 'env:' + channel_setup_names(channel.id)['token_env']:
            return False
        actions = set(session.scalars(select(PlatformEvent.action).where(
            PlatformEvent.entity_type == 'channel', PlatformEvent.entity_id == channel.id)))
        if 'channel_created' not in actions or actions - {'channel_created', 'channel_draft_edited'}:
            return False
        # Check all mapped foreign keys, including historical salon assignments,
        # health states, messages, sessions, reminders and appointments. Never
        # rely on ON DELETE CASCADE to decide whether a draft is disposable.
        table = WhatsAppChannel.__table__
        for dependent in table.metadata.tables.values():
            for fk in dependent.foreign_keys:
                if fk.column is table.c.id:
                    if session.scalar(select(fk.parent).where(fk.parent == channel.id).limit(1)) is not None:
                        return False
        return True

    def change_draft(self, token, channel_id, *, version, delete=False, runtime_allowed=False, **fields):
        from sqlalchemy import func
        try:
            with self.factory.begin() as session:
                actor = _lock_actor(session, token).require_superadmin()
                # Same channel -> provisioning lock order as status activation.
                if not lifecycle_try_exclusive(session, 'channel', channel_id):
                    raise LifecycleConflict('scope_busy')
                if not lifecycle_try_exclusive(session, 'channel', UUID(int=0)):
                    raise LifecycleConflict('scope_busy')
                channel = ChannelRepository(session).get_by_id(channel_id, lock=True)
                if channel is None:
                    raise PlatformNotFound()
                if channel_version(channel) != version:
                    raise LifecycleConflict('channel_changed')
                if not self._unused_draft(session, channel):
                    raise LifecycleConflict('draft_has_history')
                if delete and runtime_allowed:
                    raise LifecycleConflict('draft_runtime_allowed')
                if delete:
                    audit(session, actor, 'channel', channel_id, 'channel_draft_deleted')
                    session.delete(channel)
                    session.flush()
                    return {'id': str(channel_id), 'deleted': True}
                name, phone, provider_id, kind = validate_channel_draft(**fields)
                if session.scalar(select(WhatsAppChannel.id).where(
                    WhatsAppChannel.id != channel_id, WhatsAppChannel.provider == 'whapi',
                    WhatsAppChannel.provider_channel_id == provider_id).limit(1)) is not None:
                    raise LifecycleConflict('duplicate_provider_id')
                if session.scalar(select(WhatsAppChannel.id).where(
                    WhatsAppChannel.id != channel_id, WhatsAppChannel.phone_number == phone).limit(1)) is not None:
                    raise LifecycleConflict('duplicate_phone')
                channel.name = name
                channel.phone_number = phone
                channel.provider_channel_id = provider_id
                channel.channel_type = kind
                channel.updated_at = session.scalar(select(func.clock_timestamp()))
                audit(session, actor, 'channel', channel_id, 'channel_draft_edited')
                session.flush()
                return {'id': str(channel_id), 'version': channel_version(channel), 'updated': True}
        except IntegrityError:
            raise LifecycleConflict('draft_conflict') from None

    def link(self, token, channel_id, salon_id):
        try:
            with self.factory.begin() as session:
                actor = _lock_actor(session, token).require_superadmin()
                tenant_id = session.scalar(select(Salon.tenant_id).where(Salon.id == salon_id))
                if tenant_id is None:
                    raise PlatformNotFound()
                # Same lock order as platform salon lifecycle. Never wait on a
                # channel processing inbound traffic or a tenant admin mutation.
                if not lifecycle_try_exclusive(session, 'tenant', tenant_id):
                    raise LifecycleConflict('scope_busy')
                if not lifecycle_try_exclusive(session, 'channel', channel_id):
                    raise LifecycleConflict('scope_busy')
                tenant = session.get(Tenant, tenant_id, with_for_update=True)
                salon = session.get(Salon, salon_id, with_for_update=True)
                repo = ChannelRepository(session)
                channel = repo.get_by_id(channel_id, lock=True)
                if channel is None or salon is None or tenant is None:
                    raise PlatformNotFound()
                if channel.status != 'active' or tenant.status != 'active' or not salon.is_active:
                    raise LifecycleConflict('inactive_scope')
                links = list(session.scalars(select(SalonChannel).where(
                    SalonChannel.salon_id == salon_id)))
                if links:
                    if len(links) == 1 and links[0].channel_id == channel_id and links[0].is_active:
                        return dict(channel_id=str(channel_id), salon_id=str(salon_id), linked=True)
                    raise LifecycleConflict('salon_already_linked')
                if channel.channel_type == 'dedicated' and session.scalar(select(SalonChannel.salon_id).where(
                    SalonChannel.channel_id == channel_id).limit(1)) is not None:
                    raise LifecycleConflict('dedicated_occupied')
                if session.scalar(select(OutboundMessage.id).where(OutboundMessage.channel_id == channel_id,
                    OutboundMessage.status.in_(('pending','sending'))).limit(1)) is not None:
                    raise LifecycleConflict('channel_outbox_busy')
                repo.link_salon(tenant_id=tenant_id, salon_id=salon_id, channel_id=channel_id)
                audit(session, actor, 'channel', channel_id, 'salon_linked')
                audit(session, actor, 'salon', salon_id, 'channel_linked')
                return dict(channel_id=str(channel_id), salon_id=str(salon_id), linked=True)
        except IntegrityError:
            raise LifecycleConflict('link_conflict') from None
