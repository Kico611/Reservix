import asyncio
import logging
import os
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from api.webhook_v2 import create_webhook_v2_router
from api.auth.router import auth_settings, create_auth_router
from api.auth.account_router import create_account_router
from api.admin.workspace_router import create_workspace_router
from api.admin.platform_salons_router import create_platform_salons_router
from api.admin.platform_accounts_router import create_platform_accounts_router
from api.admin.platform_channels_router import create_platform_channels_router
from api.admin.platform_dashboard_router import create_platform_dashboard_router
from api.admin.platform_monitoring_router import create_platform_monitoring_router
from services.postgres.admin.platform_channels import PlatformChannelService
from services.postgres.admin.platform_dashboard import PlatformDashboardService
from services.postgres.admin.platform_monitoring import PlatformMonitoringService
from services.postgres.admin.platform_accounts import PlatformAccountService
from services.postgres.admin.platform_salons import PlatformSalonService
from api.admin.dashboard_router import create_dashboard_router
from api.admin.calendar_router import create_calendar_router
from api.admin.employee_router import create_employee_router
from api.admin.settings_router import create_settings_router
from api.admin.analytics_router import create_analytics_router
from api.admin.customer_router import create_customer_router
from api.admin.working_hours_router import create_working_hours_router
from api.admin.service_router import create_service_router
from services.postgres.admin.dashboard_service import DashboardService
from services.postgres.admin.calendar_service import CalendarService
from services.postgres.admin.employee_service import EmployeeAdminService
from services.postgres.admin.settings_service import SettingsService
from services.postgres.admin.analytics_service import AnalyticsService
from services.postgres.admin.customer_admin import CustomerAdminService
from services.postgres.admin.working_hours_admin import WorkingHoursAdminService
from services.postgres.admin.service_admin import ServiceAdminService
from services.postgres.admin.workspace_service import WorkspaceService
from services.auth.account_service import AuthAccountService
from services.auth.session_service import AuthSessionService
from core.config import CORS_ORIGINS, LOG_LEVEL
from core.runtime_environment import (is_production, validate_production_settings,
    require_production_database, require_runtime_url, require_runtime_database)
from core.logging_config import setup_logging
from core.runtime_reliability import require_current_schema, supervisor_scans_fresh
from core.database import SessionLocal, engine
from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
from integrations.whatsapp.v2.gateway import WhatsAppGateway
from integrations.whatsapp.v2.provider_factory import WhatsAppProviderFactory
from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator
from services.postgres.messaging.conversation_message_handler import ConversationMessageHandler
from services.postgres.runtime.outbox_worker import OutboxWorker
from services.postgres.runtime.dynamic_channel_runtime import dynamic_channel_runtime
from services.postgres.runtime.reminder_scheduler import ReminderScheduler
from services.postgres.runtime.reconciliation_scheduler import ReconciliationScheduler
from services.postgres.runtime.health_scheduler import HealthScheduler
from services.postgres.runtime.maintenance_scheduler import MaintenanceScheduler
from services.postgres.runtime.appointment_completion_scheduler import AppointmentCompletionScheduler
from services.postgres.runtime.monitoring_scheduler import MonitoringScheduler
from services.postgres.runtime.multi_channel_runtime import (
    multi_channel_runtime, parse_channel_ids, parse_concurrency,
)
from services.postgres.messaging.webhook_processor import WebhookProcessor

logger = logging.getLogger(__name__)


def _flag(name: str, default: str = "0") -> bool:
    value = os.getenv(name, default).strip().lower()
    if value in {"1", "true"}:
        return True
    if value in {"0", "false"}:
        return False
    raise ValueError(f"Invalid boolean configuration: {name}")


def _check_database() -> None:
    expected = os.getenv("RESERVIX_EXPECTED_DATABASE", "reservix_dev")
    with engine.connect() as connection:
        actual = connection.execute(text("SELECT current_database()")).scalar_one()
        if not expected or actual != expected:
            raise RuntimeError("Unexpected PostgreSQL database")
        if is_production():
            require_production_database(connection)
            require_current_schema(connection)
        # Check that the required outbox table exists without changing data.
        connection.execute(text("SELECT 1 FROM outbound_messages LIMIT 1"))
        connection.execute(text("SELECT 1 FROM channel_circuits LIMIT 1"))
        connection.execute(text("SELECT 1 FROM channel_health_incidents LIMIT 1"))
        connection.execute(text("SELECT 1 FROM inbound_message_watermarks LIMIT 1"))
        connection.execute(text("SELECT disposition FROM processed_webhook_messages LIMIT 1"))
        connection.execute(text("SELECT 1 FROM rate_limit_buckets LIMIT 1"))
        connection.execute(text("SELECT 1 FROM auth_sessions LIMIT 1"))
        connection.execute(text("SELECT 1 FROM password_setups LIMIT 1"))
        connection.execute(text("SELECT 1 FROM auth_account_events LIMIT 1"))


def _check_reconciliation_database() -> None:
    require_runtime_url(engine.url)
    with engine.connect() as connection:
        require_runtime_database(connection, engine.url)
        connection.execute(text("SELECT 1 FROM delivery_reconciliation_jobs LIMIT 1"))
        connection.execute(text("SELECT 1 FROM delivery_receipts LIMIT 1"))


def _check_health_scheduler_database() -> None:
    require_runtime_url(engine.url)
    with engine.connect() as connection:
        require_runtime_database(connection, engine.url)
        connection.execute(text("SELECT 1 FROM channel_health_states LIMIT 1"))
        connection.execute(text("SELECT 1 FROM channel_health_schedules LIMIT 1"))


def create_app() -> FastAPI:
    processor = WebhookProcessor(
        session_factory=SessionLocal,
        message_handler=ConversationMessageHandler(),
    )
    authenticator = WebhookAuthenticator()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        setup_logging(LOG_LEVEL)
        app.state.dynamic_channel_runtime = None
        app.state.outbox_enabled = False
        app.state.worker_task = None
        app.state.reminder_task = None
        app.state.reconciliation_task = None
        app.state.health_scheduler_task = None
        app.state.health_scheduler_enabled = False
        app.state.reconciliation_enabled = False
        app.state.reminders_enabled = False
        app.state.maintenance_task = None
        app.state.appointment_completion_task = None
        app.state.appointment_completion_enabled = False
        app.state.maintenance_enabled = False
        app.state.monitoring_task = None
        app.state.monitoring_channel_ids = ()
        app.state.monitoring_enabled = False
        app.state.runtime_progress = {}
        stop = asyncio.Event()
        try:
            validate_production_settings(engine.url)
            await run_in_threadpool(_check_database)
            if _flag("RESERVIX_AUTO_COMPLETE_ENABLED"):
                completion = AppointmentCompletionScheduler(session_factory=SessionLocal)
                await run_in_threadpool(completion.validate_startup)
                app.state.runtime_progress["appointment completion"] = completion.progress
                app.state.appointment_completion_task = asyncio.create_task(
                    completion.run_forever(stop), name="reservix-appointment-completion")
                app.state.appointment_completion_enabled = True
            maintenance_enabled = _flag("RESERVIX_MAINTENANCE_ENABLED")
            if maintenance_enabled:
                maintenance = MaintenanceScheduler(session_factory=SessionLocal)
                await run_in_threadpool(maintenance.validate_startup)
                app.state.runtime_progress["maintenance"] = maintenance.progress
                app.state.maintenance_task = asyncio.create_task(
                    maintenance.run_forever(stop), name="reservix-maintenance",
                )
                app.state.maintenance_enabled = True
            enabled = _flag("RESERVIX_OUTBOX_ENABLED")
            reminders_enabled = _flag("RESERVIX_REMINDERS_ENABLED")
            reconciliation_enabled = _flag("RESERVIX_RECONCILIATION_ENABLED")
            if reconciliation_enabled and not enabled:
                raise RuntimeError("Reconciliation requires the sandbox outbox worker")
            if reconciliation_enabled:
                await run_in_threadpool(_check_reconciliation_database)
            if reminders_enabled and not enabled:
                raise RuntimeError("Reminders require the sandbox outbox worker")
            health_enabled = _flag("RESERVIX_HEALTH_SCHEDULER_ENABLED")
            if health_enabled:
                await run_in_threadpool(_check_health_scheduler_database)
            multi_ids = parse_channel_ids(os.getenv("RESERVIX_OUTBOX_CHANNEL_IDS")) if enabled or health_enabled else ()
            if _flag("RESERVIX_DYNAMIC_CHANNELS_ENABLED"):
                if not enabled or not multi_ids:
                    raise RuntimeError("Dynamic mode requires Outbox and explicit RESERVIX_OUTBOX_CHANNEL_IDS")
                concurrency = parse_concurrency(os.getenv("RESERVIX_MULTI_CHANNEL_CONCURRENCY", "4"))
                async with dynamic_channel_runtime(app=app, stop=stop, engine=engine,
                        session_factory=SessionLocal, channel_ids=multi_ids, concurrency=concurrency,
                        force_text=_flag("RESERVIX_OUTBOX_FORCE_TEXT"), health=health_enabled,
                        reminders=reminders_enabled, reconciliation=reconciliation_enabled):
                    # Reservix dynamic operational monitor
                    if _flag("RESERVIX_MONITORING_ENABLED"):
                        monitor = MonitoringScheduler(session_factory=SessionLocal, channel_ids=multi_ids,
                            health=health_enabled, outbox=enabled, maintenance=maintenance_enabled)
                        await run_in_threadpool(monitor.validate_startup)
                        app.state.runtime_progress["monitoring"] = monitor.progress
                        app.state.monitoring_channel_ids = multi_ids
                        app.state.monitoring_task = asyncio.create_task(monitor.run_forever(stop), name="reservix-monitoring")
                        app.state.monitoring_enabled = True
                    yield
                return
            if _flag("RESERVIX_MONITORING_ENABLED"):
                monitor_ids = multi_ids or ((UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"]),) if enabled or health_enabled else ())
                app.state.monitoring_channel_ids = monitor_ids
                monitor = MonitoringScheduler(session_factory=SessionLocal, channel_ids=monitor_ids,
                    health=health_enabled, outbox=enabled, maintenance=maintenance_enabled)
                await run_in_threadpool(monitor.validate_startup)
                app.state.runtime_progress["monitoring"] = monitor.progress
                app.state.monitoring_task = asyncio.create_task(monitor.run_forever(stop), name="reservix-monitoring")
                app.state.monitoring_enabled = True
            if multi_ids:
                concurrency = parse_concurrency(os.getenv("RESERVIX_MULTI_CHANNEL_CONCURRENCY", "4"))
                async with multi_channel_runtime(app=app, stop=stop, engine=engine,
                        session_factory=SessionLocal, channel_ids=multi_ids, concurrency=concurrency,
                        outbox=enabled, reminders=reminders_enabled, reconciliation=reconciliation_enabled,
                        health=health_enabled, force_text=_flag("RESERVIX_OUTBOX_FORCE_TEXT") if enabled else False,
                        authenticator=authenticator):
                    yield
                return
            channel_id = None
            health_scheduler = None
            if health_enabled:
                health_channel_id = UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"])
                health_channel = await run_in_threadpool(processor.get_channel, health_channel_id)
                if not HealthScheduler.eligible(health_channel):
                    raise RuntimeError("Active Whapi sandbox required for health scheduler")
                health_scheduler = HealthScheduler(session_factory=SessionLocal, channel_id=health_channel_id)
            reminder_scheduler = None
            if enabled:
                # Sandbox guard: only the explicitly selected channel may send.
                channel_id = UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"])
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(20.0), follow_redirects=False,
            ) as client:
                if enabled:
                    resolver = EnvironmentCredentialResolver()
                    channel = await run_in_threadpool(processor.get_channel, channel_id)
                    if channel is None or channel.status != "active" or channel.provider.lower() != "whapi":
                        raise RuntimeError("Sandbox WhatsApp channel is unavailable")
                    # Fail startup if the channel token or webhook secret is missing.
                    resolver.resolve(channel.credential_ref)
                    secret = os.getenv(authenticator.variable_name(channel_id))
                    if not authenticator.authenticate(channel_id, secret):
                        raise RuntimeError("Sandbox webhook secret is missing or invalid")
                    gateway = WhatsAppGateway(WhatsAppProviderFactory(
                        client=client, credential_resolver=resolver,
                    ))
                    worker = OutboxWorker(
                        session_factory=SessionLocal, gateway=gateway,
                        channel_id=channel_id, retry_http_429=False,
                        force_text=_flag("RESERVIX_OUTBOX_FORCE_TEXT"),
                    )
                    if reminders_enabled:
                        reminder_scheduler = ReminderScheduler(
                            session_factory=SessionLocal, channel_id=channel_id,
                        )
                        await run_in_threadpool(reminder_scheduler.validate_startup)
                    app.state.worker_task = asyncio.create_task(
                        worker.run_forever(stop), name="reservix-outbox",
                    )
                    app.state.outbox_enabled = True
                try:
                    if health_scheduler is not None:
                        app.state.health_scheduler_task = asyncio.create_task(
                            health_scheduler.run_forever(stop), name="reservix-channel-health",
                        )
                        app.state.health_scheduler_enabled = True
                    if reminder_scheduler is not None:
                        app.state.reminder_task = asyncio.create_task(
                            reminder_scheduler.run_forever(stop), name="reservix-reminders",
                        )
                        app.state.reminders_enabled = True
                    if reconciliation_enabled:
                        scheduler = ReconciliationScheduler(
                            session_factory=SessionLocal, channel_id=channel_id,
                        )
                        app.state.reconciliation_task = asyncio.create_task(
                            scheduler.run_forever(stop), name="reservix-reconciliation",
                        )
                        app.state.reconciliation_enabled = True
                    logger.info("Reservix v2 started; outbox enabled=%s; reminders enabled=%s; reconciliation enabled=%s",
                                enabled, reminders_enabled, reconciliation_enabled)
                    yield
                finally:
                    stop.set()
                    # Await all tasks before closing HTTP and DB resources.
                    tasks = [task for task in (app.state.reminder_task, app.state.worker_task,
                                               app.state.reconciliation_task,
                                               app.state.health_scheduler_task) if task is not None]
                    if tasks:
                        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
                        for outcome in outcomes:
                            if isinstance(outcome, BaseException):
                                logger.error("Reservix background task terminated unexpectedly")
        finally:
            stop.set()
            if app.state.appointment_completion_task is not None:
                outcomes = await asyncio.gather(app.state.appointment_completion_task, return_exceptions=True)
                if any(isinstance(outcome, BaseException) for outcome in outcomes):
                    logger.error("Appointment completion task terminated unexpectedly")
            app.state.appointment_completion_enabled = False
            if app.state.maintenance_task is not None:
                outcomes = await asyncio.gather(app.state.maintenance_task, return_exceptions=True)
                if any(isinstance(outcome, BaseException) for outcome in outcomes):
                    logger.error("Database maintenance task terminated unexpectedly")
            if app.state.monitoring_task is not None:
                outcomes = await asyncio.gather(app.state.monitoring_task, return_exceptions=True)
                if any(isinstance(outcome, BaseException) for outcome in outcomes):
                    logger.error("Operational monitoring task terminated unexpectedly")
            app.state.monitoring_enabled = False
            app.state.maintenance_enabled = False
            app.state.outbox_enabled = False
            app.state.reminders_enabled = False
            app.state.reconciliation_enabled = False
            app.state.health_scheduler_enabled = False
            await run_in_threadpool(engine.dispose)
            logger.info("Reservix v2 stopped")

    app = FastAPI(title="Reservix", version="2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=CORS_ORIGINS,
        allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
    )
    app.include_router(create_webhook_v2_router(
        processor=processor, authenticator=authenticator,
    ))

    cookie_secure, auth_origins = auth_settings()
    app.include_router(create_auth_router(AuthSessionService(SessionLocal),
                                          secure=cookie_secure, origins=auth_origins))
    app.include_router(create_account_router(AuthAccountService(SessionLocal),
                                             secure=cookie_secure, origins=auth_origins))
    app.include_router(create_workspace_router(WorkspaceService(SessionLocal)))
    app.include_router(create_platform_salons_router(PlatformSalonService(SessionLocal), origins=auth_origins))
    app.include_router(create_platform_accounts_router(PlatformAccountService(SessionLocal), origins=auth_origins))
    app.include_router(create_platform_channels_router(PlatformChannelService(SessionLocal), origins=auth_origins))
    app.include_router(create_platform_dashboard_router(PlatformDashboardService(SessionLocal)))
    app.include_router(create_platform_monitoring_router(PlatformMonitoringService(SessionLocal)))
    app.include_router(create_dashboard_router(DashboardService(SessionLocal)))
    app.include_router(create_calendar_router(CalendarService(SessionLocal), origins=auth_origins))
    app.include_router(create_employee_router(EmployeeAdminService(SessionLocal), origins=auth_origins))
    app.include_router(create_settings_router(SettingsService(SessionLocal), origins=auth_origins))
    app.include_router(create_analytics_router(AnalyticsService(SessionLocal)))
    app.include_router(create_customer_router(CustomerAdminService(SessionLocal), origins=auth_origins))
    app.include_router(create_working_hours_router(WorkingHoursAdminService(SessionLocal), origins=auth_origins))
    app.include_router(create_service_router(ServiceAdminService(SessionLocal), origins=auth_origins))

    @app.get("/health/live")
    async def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready():
        try:
            await run_in_threadpool(_check_database)
        except Exception:
            raise HTTPException(status_code=503, detail="Database unavailable") from None
        dynamic = getattr(app.state, "dynamic_channel_runtime", None)
        if dynamic is not None and not dynamic.all_scans_ok():
            raise HTTPException(status_code=503, detail="Channel discovery unavailable")
        if is_production():
            if dynamic is not None and not supervisor_scans_fresh(dynamic):
                raise HTTPException(status_code=503, detail="Channel discovery stale")
            if any(not progress.healthy() for progress in app.state.runtime_progress.values()):
                raise HTTPException(status_code=503, detail="Scheduler progress stale")
        task = app.state.worker_task
        if app.state.outbox_enabled and (task is None or task.done()):
            raise HTTPException(status_code=503, detail="Outbox worker unavailable")
        reminder_task = app.state.reminder_task
        if app.state.reminders_enabled and (reminder_task is None or reminder_task.done()):
            raise HTTPException(status_code=503, detail="Reminder scheduler unavailable")
        reconciliation_task = app.state.reconciliation_task
        if app.state.reconciliation_enabled and (reconciliation_task is None or reconciliation_task.done()):
            raise HTTPException(status_code=503, detail="Reconciliation scheduler unavailable")
        health_task = app.state.health_scheduler_task
        if app.state.health_scheduler_enabled and (health_task is None or health_task.done()):
            raise HTTPException(status_code=503, detail="Health scheduler unavailable")
        completion_task = app.state.appointment_completion_task
        if app.state.appointment_completion_enabled and (completion_task is None or completion_task.done()):
            raise HTTPException(status_code=503, detail="Appointment completion unavailable")
        maintenance_task = app.state.maintenance_task
        if app.state.maintenance_enabled and (maintenance_task is None or maintenance_task.done()):
            raise HTTPException(status_code=503, detail="Database maintenance unavailable")
        monitoring_task = app.state.monitoring_task
        if app.state.monitoring_enabled and (monitoring_task is None or monitoring_task.done()):
            raise HTTPException(status_code=503, detail="Operational monitoring unavailable")
        return {"status": "ok", "outbox_enabled": app.state.outbox_enabled,
                "health_scheduler_enabled": app.state.health_scheduler_enabled}

    return app


app = create_app()
