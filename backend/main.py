from fastapi import FastAPI
import logging
from contextlib import asynccontextmanager
from core.logging_config import setup_logging
from core.config import LOG_LEVEL
from repositories.maintenance_repository import MaintenanceRepository
from tasks.scheduler import create_scheduler
from firebase_admin import credentials, firestore, initialize_app
from conversations.engine import ConversationEngine
from fastapi.middleware.cors import CORSMiddleware
from conversations.handlers import ConversationHandlers
from services.booking_service import BookingService
from repositories.booking_repository import BookingRepository
from repositories.salon_repository import SalonRepository
from repositories.schedule_repository import ScheduleRepository
from services.availability_service import AvailabilityService
from messages.formatters import formatiraj_datum
from integrations.whatsapp.whapi_client import posalji_tekst_poruku
from core.config import (
    USER_TIMEOUT,
    CORS_ORIGINS,
    FIREBASE_CREDENTIALS_PATH,
    get_my_whatsapp_number
)
from conversations.session_store import SessionStore
from api.webhook import create_webhook_router
from api.reservations import create_reservations_router

setup_logging(LOG_LEVEL)

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):

    scheduler.start()
    logger.info("Scheduler pokrenut.")

    try:
        yield

    finally:
        scheduler.shutdown(wait=True)
        logger.info("Scheduler zaustavljen.")


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------- FIREBASE INIT --------------------- #
cred = credentials.Certificate(str(FIREBASE_CREDENTIALS_PATH))
initialize_app(cred)
db = firestore.client()
print("[INFO] Firebase i Firestore klijent inicijalizirani.") # ⬅️ PRINT

maintenance_repository = MaintenanceRepository(db)

scheduler = create_scheduler(
    maintenance_repository
)

salon_repository = SalonRepository(db)
schedule_repository = ScheduleRepository(db)
availability_service = AvailabilityService(
    schedule_repository,
    salon_repository
)
booking_repository = BookingRepository(db)
booking_service = BookingService(
    booking_repository,
    salon_repository,
    send_text=posalji_tekst_poruku
)

session_store = SessionStore(timeout=USER_TIMEOUT)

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

MY_WHATSAPP_NUMBER = get_my_whatsapp_number()

app.include_router(
    create_reservations_router(
        booking_service.cancel_reservation_from_admin
    )
)
    
app.include_router(
    create_webhook_router(
        conversation_engine,
        MY_WHATSAPP_NUMBER
    )
)

app.include_router(
    create_reservations_router(
        mark_reservation_cancelled
    )
)

