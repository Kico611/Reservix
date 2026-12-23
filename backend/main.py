from fastapi import FastAPI
from datetime import datetime, timedelta, date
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
    salon_repository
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


# Ovu funkciju morate pozvati preko await run_in_threadpool
def mark_reservation_cancelled(salon_id, rezervirao, od, do, datum):
    print(f"[DB-SINK] Markiranje rezervacije kao otkazane za: {rezervirao} na {datum} {od}-{do}") # ⬅️ PRINT
    try:
        # Dohvati sve rezervacije za taj dan
        rezerv_ref = db.collection("saloni").document(salon_id).collection("raspored").document(datum)
        rasp_doc = rezerv_ref.get()
        if not rasp_doc.exists:
            print(f"[ERROR] Nije pronađen raspored za datum {datum}")
            return False

        zauzeti_termini = rasp_doc.to_dict().get("zauzeti_termini", [])
        target_term = None
        for t in zauzeti_termini:
            if t.get("rezervirao") == rezervirao and t.get("od") == od and t.get("do") == do:
                target_term = t
                break

        if not target_term:
            print(f"[ERROR] Nije pronađena rezervacija za {rezervirao} od {od} do {do} na {datum}")
            return False

        # Oznaci termin kao otkazan u rasporedu
        target_term["status"] = "otkazan"
        raspored_ref.update({"zauzeti_termini": zauzeti_termini})
        print(f"[INFO] Termin uspješno otkazan za {rezervirao}")

        # Pošalji poruku korisniku (Ovo će se izvršiti SINKRONO unutar thread poola!)
        user_phone = target_term["rezervirao"]
        usluga_id = target_term.get("usluga_id", "")
        usluga_naziv = salon_repository.get_service_name(salon_id, usluga_id)
        salon = salon_repository.get_salon(salon_id)
        salon_naziv = (salon.get("naziv", "Salon")
                         if salon is not None
                        else "Salon" )
        poruka = (
                    f"⚠️ Žao nam je, ali tvoj termin je otkazan.\n\n"
                    f"{formatiraj_datum(datum)}\n"
                    f"⏰ Vrijeme: {od} - {do}\n"
                    f"💇 Usluga: {usluga_naziv}\n"
                    f"🏢 Salon: {salon_naziv}\n\n"
                    f"🙏 Hvala na razumijevanju!"
        )

        print("[WARNING] Slanje poruke korisniku unutar threadpoola nije čisto ASYNC, ali prihvaćeno za frontend otkazivanje.") # ⬅️ PRINT
        return True

    except Exception as e:
        print(f"[ERROR] mark_reservation_cancelled: {e}")
        return False
    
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

