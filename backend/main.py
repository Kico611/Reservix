import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.config import (
    USER_TIMEOUT,
    CORS_ORIGINS,
    LOG_LEVEL,
    get_my_whatsapp_number
)

from core.firebase import get_firestore_client
from core.logging_config import setup_logging

from repositories.salon_repository import SalonRepository
from repositories.schedule_repository import ScheduleRepository
from repositories.booking_repository import BookingRepository
from repositories.maintenance_repository import MaintenanceRepository

from services.availability_service import AvailabilityService
from services.booking_service import BookingService

from conversations.session_store import SessionStore
from conversations.handlers import ConversationHandlers
from conversations.engine import ConversationEngine

from integrations.whatsapp.whapi_client import posalji_tekst_poruku

from api.webhook import create_webhook_router
from api.reservations import create_reservations_router

from tasks.scheduler import create_scheduler


# ---------------- LOGGING ---------------- #

setup_logging(LOG_LEVEL)

logger = logging.getLogger(__name__)


# ---------------- CONFIGURATION ---------------- #

MY_WHATSAPP_NUMBER = get_my_whatsapp_number()


# ---------------- DATABASE ---------------- #

db = get_firestore_client()


# ---------------- REPOSITORIES ---------------- #

salon_repository = SalonRepository(db)
schedule_repository = ScheduleRepository(db)
booking_repository = BookingRepository(db)
maintenance_repository = MaintenanceRepository(db)


# ---------------- SERVICES ---------------- #

availability_service = AvailabilityService(
    schedule_repository,
    salon_repository
)

booking_service = BookingService(
    booking_repository,
    salon_repository,
    send_text=posalji_tekst_poruku
)


# ---------------- CONVERSATIONS ---------------- #

session_store = SessionStore(
    timeout=USER_TIMEOUT
)

handlers = ConversationHandlers(
    session_store=session_store,
    salon_repository=salon_repository,
    availability_service=availability_service,
    booking_service=booking_service,
    send_text=posalji_tekst_poruku
)

conversation_engine = ConversationEngine(
    session_store=session_store,
    handlers=handlers,
    salon_repository=salon_repository,
    send_text=posalji_tekst_poruku
)


# ---------------- APPLICATION LIFECYCLE ---------------- #

@asynccontextmanager
async def lifespan(app: FastAPI):

    scheduler = create_scheduler(
        maintenance_repository
    )

    scheduler.start()

    logger.info("Reservix backend pokrenut.")

    try:
        yield

    finally:
        scheduler.shutdown(wait=True)

        logger.info("Reservix backend zaustavljen.")


# ---------------- FASTAPI ---------------- #

app = FastAPI(
    title="Reservix API",
    version="2.0.0",
    lifespan=lifespan
)


# ---------------- MIDDLEWARE ---------------- #

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)


# ---------------- API ROUTERS ---------------- #

app.include_router(
    create_webhook_router(
        conversation_engine,
        MY_WHATSAPP_NUMBER
    )
)

app.include_router(
    create_reservations_router(
        booking_service.cancel_reservation_from_admin
    )
)