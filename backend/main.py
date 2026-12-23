from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from datetime import datetime, timedelta, date
from time import time
from firebase_admin import credentials, firestore, initialize_app
import json
from fastapi.middleware.cors import CORSMiddleware
from conversations.handlers import ConversationHandlers
from services.booking_service import BookingService
from repositories.booking_repository import BookingRepository
from repositories.salon_repository import SalonRepository
from apscheduler.schedulers.background import BackgroundScheduler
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
from conversations.states import ConversationState
from conversations.session_store import SessionStore

app = FastAPI()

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
handlers = ConversationHandlers(
    session_store=session_store,
    salon_repository=salon_repository,
    availability_service=availability_service,
    booking_service=booking_service,
    send_text=posalji_tekst_poruku
)

session_store = SessionStore(timeout=USER_TIMEOUT)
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

# ----------------- WEBHOOK ----------------- #

@app.post("/webhook/")
async def webhook(request: Request):
    
    # Prva I/O operacija mora biti await
    data = await request.json() 
    session_store.cleanup_expired()
    
    messages = data.get("messages", [])
    if messages:
        prva_poruka = messages[0]
        sender = prva_poruka.get("from", "").strip()
        incoming_msg = prva_poruka.get("text", {}).get("body", "")
    else:
        sender = (data.get("From") or data.get("from") or "").strip()
        incoming_msg = data.get("Body") or data.get("body") or ""
        
    print(f"[DEBUG] Poruka od: {sender}, Sadržaj: '{incoming_msg}'") # ⬅️ PRINT
    
    def normalize_number(broj):
        return ''.join(c for c in broj if c.isdigit())
        
    if not sender: 
        print("[ERROR] Nema pošiljatelja.") # ⬅️ PRINT
        return Response(content="", media_type="application/xml")
    if normalize_number(sender) == normalize_number(MY_WHATSAPP_NUMBER):
        print("[DEBUG] Poruka od vlastitog bota, ignoriram da spriječim echo.")
        return Response(content="", media_type="application/xml")
        
    incoming_msg = incoming_msg.strip().lower() if incoming_msg else ""
    
    session_store.touch(sender)
    step = session_store.get_state(sender)

    # ⚠️ Sinkrona funkcija koja se treba izvršiti u thread poolu
    print("[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje salona za provjeru.") # ⬅️ PRINT
    salons = await run_in_threadpool(salon_repository.get_all_salons)
    
    if not salons:
        print("[DEBUG] Nema salona. Šaljem grešku.") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, "⚠️ Trenutno nema dostupnih salona.") # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- OTKAZIVANJE ---
    if incoming_msg in ["otkaži", "otkazi"]:
        print(f"[DEBUG] Preusmjeravanje na handle_cancel.") # ⬅️ PRINT
        await handlers.show_reservations(sender) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    if step == "cancel_select":
        print(f"[DEBUG] Ulazak u cancel_select logiku.") # ⬅️ PRINT
        await handlers.cancel_reservation(sender, incoming_msg) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- ODABIR SALONA ---
    if step == ConversationState.IDLE or incoming_msg == "termin": # Dodana "termin" za novi start
        print(f"[DEBUG] Preusmjeravanje na handle_select_salon (step 0/termin).") # ⬅️ PRINT
        await handlers.show_salons(sender) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    if step == ConversationState.SELECT_SALON:
        print(f"[DEBUG] Ulazak u odabir salona (step 1). Poruka: {incoming_msg}") # ⬅️ PRINT
        if incoming_msg == "0":
            session_store.get_session(sender)["step"] = ConversationState.IDLE
            print(f"[DEBUG] Povratak na step 0.") # ⬅️ PRINT
            await handlers.show_salons(sender) # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        if not incoming_msg.isdigit():
            print(f"[DEBUG] Nevaljan unos. Šaljem uputu.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Mlimo unesite obični broj(npr. 1 ili 2) koji se nalazi u emojiju.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        odabrani_broj = int(incoming_msg)
        salon_map = session_store.get_session(sender).get("salon_map", {})
        if odabrani_broj not in salon_map:
            print(f"[DEBUG] Nevaljan broj salona.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Niste poslali valjani broj. Molimo pokušajte ponovno.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        salon_id = salon_map[odabrani_broj]
        session_store.get_session(sender)["salon_id"] = salon_id
        print(f"[DEBUG] Odabran salon: {salon_id}. Preusmjeravanje na odabir usluge.") # ⬅️ PRINT
        await handlers.show_services(sender, salon_id) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- ODABIR USLUGE ---
    if step == ConversationState.SELECT_SERVICE:
        print(f"[DEBUG] Ulazak u odabir usluge (step {ConversationState.SELECT_SERVICE}). Poruka: {incoming_msg}") # ⬅️ PRINT
        if incoming_msg == "0":
            session_store.get_session(sender)["step"] = ConversationState.IDLE
            print(f"[DEBUG] Povratak na step {ConversationState.IDLE}.") # ⬅️ PRINT
            await handlers.show_salons(sender) # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        if not incoming_msg.isdigit():
            print(f"[DEBUG] Nevaljan unos. Šaljem uputu.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Molimo uneste obični broj(npr.1 ili 2) koji se nalazi u emojiju.\n↩️ Za povratak na prethodni korak pošaljite 0.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        odabrani_broj = int(incoming_msg)
        service_map = session_store.get_session(sender).get("service_map", {})
        if odabrani_broj not in service_map:
            print(f"[DEBUG] Nevaljan broj usluge.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Niste poslali valjani broj usluge. Molimo pokušajte ponovno.\n↩️ Za povratak na prethodni korak pošaljite 0.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        service_id = service_map[odabrani_broj]
        session_store.get_session(sender)["service_id"] = service_id
        session_store.get_session(sender)["step"] = ConversationState.SELECT_APPOINTMENT
        print(f"[DEBUG] Odabrana usluga: {service_id}. Preusmjeravanje na odabir termina.") # ⬅️ PRINT
        await handlers.show_appointments(sender, session_store.get_session(sender)["salon_id"]) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- ODABIR TERMINA ---
    if step == ConversationState.SELECT_APPOINTMENT:
        print(f"[DEBUG] Ulazak u odabir termina (step {ConversationState.SELECT_APPOINTMENT}). Poruka: {incoming_msg}") # ⬅️ PRINT
        if incoming_msg == "0":
            salon_id = session_store.get_session(sender)["salon_id"]
            # ⚠️ Sinkrona funkcija koja se treba izvršiti u thread poolu
            print("[DB-ASYNC] Poziv run_in_threadpool za provjeru broja usluga za povratak.") # ⬅️ PRINT
            usluge = await run_in_threadpool(salon_repository.get_salon_services, salon_id)

            if len(usluge) == 1:
                session_store.get_session(sender)["step"] = ConversationState.IDLE
                print(f"[DEBUG] Povratak na step {ConversationState.IDLE} (samo 1 usluga).") # ⬅️ PRINT
                await handlers.show_salons(sender) # ⬅️ AWAIT
            else:
                session_store.get_session(sender)["step"] = ConversationState.SELECT_SERVICE
                print(f"[DEBUG] Povratak na step {ConversationState.SELECT_SERVICE} (više usluga).") # ⬅️ PRINT
                await handlers.show_services(sender, salon_id) # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")

        if not incoming_msg.isdigit():
            print(f"[DEBUG] Nevaljan unos. Šaljem uputu.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Molimo unesite obični broj(npr.3 ili 14) koji se nalazi pored termina u emojiju.\n↩️ Za povratak na prethodni korak pošaljite 0.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")

        print(f"[DEBUG] Preusmjeravanje na handle_step_2 za rezervaciju.") # ⬅️ PRINT
        await handlers.book_appointment(sender, incoming_msg, session_store.get_session(sender)["salon_id"]) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    print(f"[DEBUG] Kraj webhooka. Step: {step}. Nepodržano stanje/poruka.") # ⬅️ PRINT
    return Response(content="", media_type="application/xml")


@app.post("/cancel_reservation/")
async def cancel_reservation_frontend(payload: dict):
    print("\n--- FRONTEND CANCEL ULAZ ---") # ⬅️ PRINT
    salon_id = payload.get("salonId")
    rezervirao = payload.get("rezervirao")
    od = payload.get("od")
    do = payload.get("do")
    datum = payload.get("datum")

    print(f"[DEBUG] Podaci za otkazivanje: Salon:{salon_id}, Rezervirao:{rezervirao}, Datum:{datum}") # ⬅️ PRINT

    if not all([salon_id, rezervirao, od, do, datum]):
        print("[ERROR] Nedostaju podaci za otkazivanje.") # ⬅️ PRINT
        return {"success": False, "error": "Nedostaju podaci"}

    # ⚠️ Sinkrona funkcija koja se treba izvršiti u thread poolu
    print("[DB-ASYNC] Poziv run_in_threadpool za mark_reservation_cancelled.") # ⬅️ PRINT
    uspjeh = await run_in_threadpool(mark_reservation_cancelled, salon_id, rezervirao, od, do, datum)

    if uspjeh:
        print("[DEBUG] Frontend otkazivanje USPJEŠNO.") # ⬅️ PRINT
        return {"success": True}
    else:
        print("[DEBUG] Frontend otkazivanje NEUSPJEŠNO.") # ⬅️ PRINT
        return {"success": False, "error": f"Nije moguće otkazati termin za {rezervirao}"}

# Ova funkcija ostaje sinkrona jer se poziva iz BackgroundScheduler-a
def ocisti_istekle_rasporede_i_rezervacije():
    print("\n--- SCHEDULER: ČIŠĆENJE BAZE ---") # ⬅️ PRINT
    try:
        saloni_ref = db.collection("saloni")
        danas = datetime.today().date()
        
        for salon_doc in saloni_ref.stream():
            salon_id = salon_doc.id
            raspored_ref = saloni_ref.document(salon_id).collection("raspored")
            rezervacije_ref = saloni_ref.document(salon_id).collection("rezervacije")
            
            # 🔸 Briši stare rasporede
            for doc in raspored_ref.stream():
                datum_str = doc.id
                try:
                    datum_doc = datetime.strptime(datum_str, "%Y-%m-%d").date()
                except ValueError:
                    continue
                
                if datum_doc < danas:
                    raspored_ref.document(doc.id).delete()
                    print(f"[INFO] Izbrisan raspored {doc.id} u salonu {salon_id}")

            # 🔸 Briši stare rezervacije
            for rez_doc in rezervacije_ref.stream():
                rez_data = rez_doc.to_dict()
                datum_str = rez_data.get("datum")
                if not datum_str:
                    rezervacije_ref.document(rez_doc.id).delete()
                    print(f"[INFO] Izbrisana rezervacija {rez_doc.id} (nema datuma)")
                    continue

                try:
                    datum_rez = datetime.strptime(datum_str, "%Y-%m-%d").date()
                except ValueError:
                    continue

                if datum_rez < danas:
                    rezervacije_ref.document(rez_doc.id).delete()
                    print(f"[INFO] Izbrisana rezervacija {rez_doc.id} (istekla)")

    except Exception as e:
        print(f"[ERROR] ocisti_istekle_rasporede_i_rezervacije: {e}")

# ----------------- SCHEDULER START ----------------- #

scheduler = BackgroundScheduler()
# Pokreni čišćenje baze svaki dan u 3:00 ujutro
scheduler.add_job(ocisti_istekle_rasporede_i_rezervacije, 'cron', hour=3, minute=0)

@app.on_event("startup")
async def startup_event():
    print("[INFO] Pokretanje BackgroundScheduler-a.") # ⬅️ PRINT
    scheduler.start()

@app.on_event("shutdown")
def shutdown_event():
    print("[INFO] Zaustavljanje BackgroundScheduler-a.") # ⬅️ PRINT
    scheduler.shutdown()
