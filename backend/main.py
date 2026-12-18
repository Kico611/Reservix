from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from datetime import datetime, timedelta, date
from time import time
from firebase_admin import credentials, firestore, initialize_app
from dotenv import load_dotenv
import json
import httpx
import os
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler

load_dotenv()
app = FastAPI()

# Dodaj ovo za CORS
origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------- FIREBASE INIT --------------------- #
cred = credentials.Certificate("serviceAccountKey.json")
initialize_app(cred)
db = firestore.client()
print("[INFO] Firebase i Firestore klijent inicijalizirani.") # ⬅️ PRINT

user_state = {}
WHAPI_TOKEN = os.getenv("WHAPI_TOKEN")
USER_TIMEOUT = 600  # 10 minuta
MY_WHATSAPP_NUMBER = "38763187088"
# --------------------- POMOĆNE FUNKCIJE --------------------- #

# 🌟 ASINKRONA VERZIJA posalji_tekst_poruku
async def posalji_tekst_poruku(broj, poruka):
    print(f"[DEBUG-SEND] Pokušaj slanja poruke na {broj}. Sadržaj: {poruka[:50]}...") # ⬅️ PRINT
    try:
        broj_ispravan = ''.join(c for c in broj if c.isdigit() or c == '-')
        if not broj_ispravan: 
            print("[ERROR] Broj je neispravan.") # ⬅️ PRINT
            return False
        broj_ispravan += "@s.whatsapp.net"
        payload_dict = {"to": broj_ispravan, "body": poruka}
        payload = json.dumps(payload_dict, ensure_ascii=False)
        headers = {
            "content-type": "application/json; charset=utf-8",
            "authorization": f"Bearer {WHAPI_TOKEN}"
        }
        
        # Koristi httpx.AsyncClient
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post("https://gate.whapi.cloud/messages/text", 
                                         content=payload.encode('utf-8'),
                                         headers=headers)
            
            if response.status_code < 300:
                print(f"[INFO-SEND] Poruka uspješno poslana. Status: {response.status_code}") # ⬅️ PRINT
                return True
            else:
                print(f"[ERROR-SEND] Slanje poruke neuspješno. Status: {response.status_code}, Odgovor: {response.text}") # ⬅️ PRINT
                return False
                
    except Exception as e:
        print(f"[ERROR] posalji_tekst_poruku: {e}") # ⬅️ PRINT
        return False

def broj_u_emoji(broj):
    emoji_map = {'0':'0️⃣','1':'1️⃣','2':'2️⃣','3':'3️⃣','4':'4️⃣','5':'5️⃣','6':'6️⃣','7':'7️⃣','8':'8️⃣','9':'9️⃣'}
    return ''.join(emoji_map[c] for c in str(broj))

def formatiraj_datum(datum_str):
    dt = datetime.strptime(datum_str, "%Y-%m-%d")
    dani_hr = {"Monday":"Ponedjeljak","Tuesday":"Utorak","Wednesday":"Srijeda","Thursday":"Četvrtak",
               "Friday":"Petak","Saturday":"Subota","Sunday":"Nedjelja"}
    mjeseci_hr = {1:"siječnja",2:"veljače",3:"ožujka",4:"travnja",5:"svibnja",6:"lipnja",
                  7:"srpnja",8:"kolovoza",9:"rujna",10:"listopada",11:"studenoga",12:"prosinca"}
    dan_hr = dani_hr.get(dt.strftime("%A"), dt.strftime("%A"))
    mjesec_hr = mjeseci_hr[dt.month]
    return f"📌{dan_hr}, {dt.day}.{mjesec_hr}"

# Ova funkcija ostaje sinkrona jer ne radi I/O
def posalji_listu_termina_tekstom(broj, termini, salon_naziv=""):
    print(f"[DEBUG] Generiranje liste termina za {broj}, salon: {salon_naziv}") # ⬅️ PRINT
    broj_ispravan = ''.join(c for c in broj if c.isdigit() or c == '-')
    if not broj_ispravan: return "", {}
    broj_ispravan += "@s.whatsapp.net"
    poruka = f"🗓️ Slobodni termini u salonu *{salon_naziv}*\n\n"
    brojac = 1
    termin_map = {}

    for dan in sorted(termini, key=lambda d: d["datum"]):
        datum = dan["datum"]
        termini_dana = sorted(dan["termini"], key=lambda t: t["vrijeme"])
        jutro, popodne = [], []

        for termin in termini_dana:
            sati = int(termin.get("vrijeme","00:00").split(":")[0])
            if sati < 12: jutro.append((brojac, termin))
            else: popodne.append((brojac, termin))
            termin_map[brojac] = (datum, termin["vrijeme"], termin["do"])
            brojac += 1

        poruka += f"*{formatiraj_datum(datum)}*\n"

        def ispisi_termini(lista):
            redovi = []
            for i in range(0, len(lista), 3):
                chunk = lista[i:i+3]
                redovi.append(', '.join(f'{broj_u_emoji(n)} {t["vrijeme"]}' for n,t in chunk))
            return '\n'.join(redovi) + '\n'

        if jutro: poruka += "☀️ Jutro:\n" + ispisi_termini(jutro)
        if popodne: poruka += "🌙 Popodne:\n" + ispisi_termini(popodne)
        poruka += "\n"

    poruka += "➡️ Pošalji *broj termina* kojeg želiš rezervirati\nℹ️ Ako želite otkazati termin, pošaljite *otkazi* ili *otkaži*."
    return poruka, termin_map

# --------------------- FIRESTORE FUNKCIJE (SVE SU SINKRONE) --------------------- #
# Ne diramo ih jer se pozivaju preko await run_in_threadpool

def get_salon_services(salon_id):
    print(f"[DB-SINK] Dohvaćanje usluga za salon: {salon_id}") # ⬅️ PRINT
    try:
        services_ref = db.collection("saloni").document(salon_id).collection("usluge")
        usluge = [{"id": doc.id, **doc.to_dict()} for doc in services_ref.stream()]
        print(f"[DB-SINK] Pronađeno {len(usluge)} usluga.") # ⬅️ PRINT
        return usluge
    except Exception as e:
        print(f"[ERROR] get_salon_services: {e}")
        return []

def termin_u_pauzi(poc, trajanje_min, pauze):
    # ... (vaš kod ostaje isti)
    kraj = poc + timedelta(minutes=trajanje_min)
    for p in pauze:
        p_od = datetime.strptime(p["od"], "%H:%M")
        p_do = datetime.strptime(p["do"], "%H:%M")
        # provjeri preklapanje
        if poc < p_do and kraj > p_od:
            return True
    return False

def generiraj_slobodne_termini(pocetak, kraj, zauzeti, trajanje, pauze=None, datum=None):
    # ... (vaš kod ostaje isti)
    from datetime import datetime, timedelta

    slobodni = []
    sada = datetime.now()
    if datum is None:
        datum = sada.date()

    poc = datetime.strptime(pocetak, "%H:%M")
    kraj_dt = datetime.strptime(kraj, "%H:%M")
    zauzeti_sort = sorted(zauzeti, key=lambda z: datetime.strptime(z["od"], "%H:%M"))
    i = 0

    while poc + timedelta(minutes=trajanje) <= kraj_dt:

        termin_dt = datetime.combine(datum, poc.time())

        # --- NOVO: preskakanje termina koji su preblizu sada samo za današnji dan ---
        if datum == sada.date() and termin_dt < sada + timedelta(hours=1):
            poc += timedelta(minutes=trajanje)
            continue

        # preskakanje zauzetih termina
        while i < len(zauzeti_sort):
            z_od = datetime.strptime(zauzeti_sort[i]["od"], "%H:%M")
            z_do = datetime.strptime(zauzeti_sort[i]["do"], "%H:%M")
            if poc + timedelta(minutes=trajanje) <= z_od:
                break
            elif poc < z_do:
                poc = z_do
                i += 1
            else:
                i += 1

        # preskakanje pauza
        if pauze and termin_u_pauzi(poc, trajanje, pauze):
            for p in pauze:
                p_od = datetime.strptime(p["od"], "%H:%M")
                p_do = datetime.strptime(p["do"], "%H:%M")
                if poc < p_do and poc + timedelta(minutes=trajanje) > p_od:
                    poc = p_do
                    break
            continue

        # dodavanje termina
        if poc + timedelta(minutes=trajanje) <= kraj_dt:
            slobodni.append({
                "vrijeme": poc.strftime("%H:%M"),
                "do": (poc + timedelta(minutes=trajanje)).strftime("%H:%M")
            })
            poc += timedelta(minutes=trajanje)
        else:
            break

    return slobodni

def get_appointments(salon_id, service_id=None):
    print(f"[DB-SINK] Dohvaćanje slobodnih termina za salon: {salon_id}, usluga: {service_id}") # ⬅️ PRINT
    appointments = []
    try:
        raspored_ref = db.collection("saloni").document(salon_id).collection("raspored")
        usluge = {u['id']: u for u in get_salon_services(salon_id)} # OPREZ: rekursivni poziv Firebase funkciji
        
        today = date.today()

        for datum_doc in raspored_ref.stream():
            datum_str = datum_doc.id
            try:
                datum_obj = datetime.strptime(datum_str, "%Y-%m-%d").date()
            except ValueError:
                continue

            if datum_obj < today:
                continue

            data = datum_doc.to_dict()
            pocetak = data.get("pocetak_rada", "09:00")
            kraj = data.get("kraj_rada", "17:00")
            zauzeti = data.get("zauzeti_termini", [])
            pauze = data.get("pauze", [])
            trajanje = usluge.get(service_id, {}).get("trajanje", 30)

            slobodni = generiraj_slobodne_termini(pocetak, kraj, zauzeti, trajanje, pauze=pauze,datum=datum_obj )
            if slobodni:
                appointments.append({"datum": datum_str, "termini": slobodni})
        
        print(f"[DB-SINK] Generirano {sum(len(a['termini']) for a in appointments)} slobodnih termina.") # ⬅️ PRINT

    except Exception as e:
        print(f"[ERROR] get_appointments: {e}")

    return appointments

# NOTE: Kod za book_appointment_in_firestore ostaje sinkron, ali ga
# moramo pozvati preko await run_in_threadpool
def book_appointment_in_firestore(salon_id, date_str, od, do, user_phone, usluga_id):
    print(f"[DB-SINK-TRANS] Pokušaj rezervacije termina {od}-{do} na {date_str} za {user_phone}") # ⬅️ PRINT
    db_ref = db.collection("saloni").document(salon_id)
    raspored_ref = db_ref.collection("raspored").document(date_str)
    rezerv_ref = db_ref.collection("rezervacije")

    @firestore.transactional
    def transaction_func(transaction):
        doc = raspored_ref.get(transaction=transaction)
        if not doc.exists:
            print("[DB-SINK-TRANS] Raspored za datum ne postoji.") # ⬅️ PRINT
            return False

        data = doc.to_dict()
        zauzeti = data.get("zauzeti_termini", [])

        od_dt = datetime.strptime(od, "%H:%M").time()
        do_dt = datetime.strptime(do, "%H:%M").time()

        for z in zauzeti:
            z_od = datetime.strptime(z["od"], "%H:%M").time()
            z_do = datetime.strptime(z["do"], "%H:%M").time()
            if not (do_dt <= z_od or od_dt >= z_do):
                print("[DB-SINK-TRANS] Preklapanje termina unutar transakcije. Rezervacija neuspješna.") # ⬅️ PRINT
                return False

        novi_termin = {
            "od": od,
            "do": do,
            "rezervirao": user_phone,
            "usluga_id": usluga_id,
        }
        transaction.update(raspored_ref, {
            "zauzeti_termini": firestore.ArrayUnion([novi_termin])
        })

        termin_broj = str(int(time() * 1000000))
        rezerv_data = {
            "datum": date_str,
            "od": od,
            "do": do,
            "rezervirao": user_phone,
            "usluga_id": usluga_id,
            "termin_broj": termin_broj,
            "vrijeme_rezervacije": datetime.utcnow().isoformat()
        }
        rezerv_doc_ref = rezerv_ref.document(termin_broj)
        transaction.set(rezerv_doc_ref, rezerv_data)
        print(f"[DB-SINK-TRANS] Uspješna rezervacija. Termin broj: {termin_broj}") # ⬅️ PRINT
        return True

    try:
        transaction = db.transaction()
        return transaction_func(transaction)
    except Exception as e:
        print(f"[ERROR] book_appointment_in_firestore (transaction): {e}") # ⬅️ PRINT
        return False
    
def get_user_reservations(sender, salon_id):
    print(f"[DB-SINK] Dohvaćanje rezervacija za korisnika: {sender} u salonu {salon_id}") # ⬅️ PRINT
    rezervacije = []
    try:
        rezerv_ref = db.collection("saloni").document(salon_id).collection("rezervacije")
        for doc in rezerv_ref.stream():
            data = doc.to_dict()
            if data.get("rezervirao") == sender:
                # Provjeri je li datum u budućnosti ili je danas a termin još nije prošao
                datum_obj = datetime.strptime(data["datum"], "%Y-%m-%d").date()
                od_time = datetime.strptime(data["od"], "%H:%M").time()
                sada = datetime.now()
                if datum_obj > sada.date() or (datum_obj == sada.date() and od_time > sada.time()):
                    rezervacije.append(data)
        print(f"[DB-SINK] Pronađeno {len(rezervacije)} aktivnih rezervacija.") # ⬅️ PRINT
    except Exception as e:
        print(f"[ERROR] get_user_reservations_by_number: {e}")
    return rezervacije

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
        usluga_naziv = get_service_name(salon_id, usluga_id)
        salon_doc = db.collection("saloni").document(salon_id).get()
        salon_naziv = salon_doc.to_dict().get("naziv", "Salon") if salon_doc.exists else "Salon"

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

# Ovu funkciju morate pozvati preko await run_in_threadpool
def cancel_reservation_by_number(salon_id, termin_broj):
    print(f"[DB-SINK] Otkazivanje rezervacije broj: {termin_broj}") # ⬅️ PRINT
    try:
        rezerv_ref = db.collection("saloni").document(salon_id).collection("rezervacije").document(str(termin_broj))
        rez_doc = rezerv_ref.get()
        if not rez_doc.exists: return False
        data = rez_doc.to_dict()
        datum, od, do = data["datum"], data["od"], data["do"]

        # 1. Izbriši iz rasporeda
        raspored_ref = db.collection("saloni").document(salon_id).collection("raspored").document(datum)
        rasp_doc = raspored_ref.get()
        if rasp_doc.exists:
            zauzeti = rasp_doc.to_dict().get("zauzeti_termini", [])
            novi_zauzeti = [t for t in zauzeti if not (t["od"]==od and t["do"]==do and t["rezervirao"]==data["rezervirao"])]
            raspored_ref.update({"zauzeti_termini": novi_zauzeti})
            print(f"[DB-SINK] Termin uklonjen iz rasporeda za {datum}.") # ⬅️ PRINT

        # 2. Izbriši iz rezervacije
        rezerv_ref.delete()
        print(f"[DB-SINK] Rezervacija {termin_broj} obrisana.") # ⬅️ PRINT
        return True
    except Exception as e:
        print(f"[ERROR] cancel_reservation_by_number: {e}")
        return False


def get_service_name(salon_id, service_id):
    # ... (vaš kod)
    usluge = get_salon_services(salon_id)
    for u in usluge:
        if u['id'] == service_id: return u['naziv']
    return "Usluga"

# ----------------- USER STATE ----------------- #

def ocisti_zastarjela_stanja():
    print("[DEBUG-STATE] Pokrećem čišćenje zastarjelih stanja.") # ⬅️ PRINT
    global user_state
    trenutno_vrijeme = time()
    broj_prije = len(user_state)
    user_state = {k:v for k,v in user_state.items() if trenutno_vrijeme - v.get("timestamp",0) <= USER_TIMEOUT}
    broj_poslije = len(user_state)
    if broj_prije != broj_poslije:
        print(f"[DEBUG-STATE] Očišćeno {broj_prije - broj_poslije} stanja.") # ⬅️ PRINT

# ----------------- HANDLE FUNCTIONS (SVE SADA ASYNC) ----------------- #

async def handle_select_salon(sender):
    print(f"[HANDLER] {sender}: ulazak u handle_select_salon (step 0/1)") # ⬅️ PRINT
    print("[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje salona.") # ⬅️ PRINT
    salons = await run_in_threadpool(lambda: list(db.collection("saloni").stream()))
    print(f"[DB-ASYNC] Dohvaćeno {len(salons)} salona.") # ⬅️ PRINT
    
    poruka = "🏢 Odaberite salon:\n\n"
    salon_map = {}
    for i, s in enumerate(salons, 1):
        data = s.to_dict()
        poruka += f"{broj_u_emoji(i)} {data.get('naziv', 'Salon')}\n"
        salon_map[i] = s.id
    user_state[sender]["step"] = 1
    user_state[sender]["salon_map"] = salon_map
    print(f"[HANDLER] {sender}: Ažurirano stanje na step 1. Šaljem poruku odabira salona.") # ⬅️ PRINT
    await posalji_tekst_poruku(sender, poruka) # ⬅️ AWAIT

async def handle_select_service(sender, salon_id):
    print(f"[HANDLER] {sender}: ulazak u handle_select_service (step 1/2.5) za salon: {salon_id}") # ⬅️ PRINT
    print("[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje usluga.") # ⬅️ PRINT
    usluge = await run_in_threadpool(get_salon_services, salon_id)
    print(f"[DB-ASYNC] Dohvaćeno {len(usluge)} usluga.") # ⬅️ PRINT
    if not usluge:
        print(f"[HANDLER] {sender}: Nema usluga. Šaljem grešku.") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, "⚠️ Trenutno nema dostupnih usluga.") # ⬅️ AWAIT
        return

    if len(usluge) == 1:
        print(f"[HANDLER] {sender}: Samo 1 usluga ({usluge[0]['id']}). Preskačem odabir usluge.") # ⬅️ PRINT
        user_state[sender]["service_id"] = usluge[0]['id']
        user_state[sender]["step"] = 3
        await handle_step_1(sender, salon_id) # ⬅️ AWAIT
        return

    poruka = "✂️ Odaberite uslugu:\n\n"
    service_map = {}
    for i, u in enumerate(usluge, 1):
        poruka += f"{broj_u_emoji(i)} {u['naziv']} ({u['cijena']} KM)\n"
        service_map[i] = u['id']

    user_state[sender]["step"] = 2.5
    user_state[sender]["service_map"] = service_map
    poruka += "\n↩️ Za povratak na prethodni korak pošaljite 0."
    print(f"[HANDLER] {sender}: Ažurirano stanje na step 2.5. Šaljem poruku odabira usluge.") # ⬅️ PRINT
    await posalji_tekst_poruku(sender, poruka) # ⬅️ AWAIT


async def handle_step_1(sender, salon_id):
    print(f"[HANDLER] {sender}: ulazak u handle_step_1 (step 3/2) za salon: {salon_id}") # ⬅️ PRINT
    try:
        service_id = user_state[sender]["service_id"]
        print("[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje termina.") # ⬅️ PRINT
        termini = await run_in_threadpool(get_appointments, salon_id, service_id)
        if not termini:
            print(f"[HANDLER] {sender}: Nema slobodnih termina.")
            await posalji_tekst_poruku(
                sender,
                 "🙂 Hej! Trenutno nema slobodnih termina za odabrani salon.\n\n"
                 "🔁 Molimo pokušajte kasnije ili odaberite drugi salon.\n"
                 "💬 Za izbor drugog salona, pošaljite poruku: 'termin'.\n"
                 "✨ Hvala na strpljenju!"
            )
            user_state[sender]["step"] = 0
            return
        print(f"[DB-ASYNC] Dohvaćeno {len(termini)} dana sa terminima.")
        # OPREZ: Potreban await za firestore dokument get/to_dict
        print("[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje naziva salona.") # ⬅️ PRINT
        salon_doc = await run_in_threadpool(db.collection("saloni").document(salon_id).get)
        salon_naziv = salon_doc.to_dict().get("naziv", "Salon") if salon_doc.exists else ""
        
        poruka, termin_map = posalji_listu_termina_tekstom(sender, termini, salon_naziv)
        user_state[sender]["step"] = 2
        user_state[sender]["termin_map"] = termin_map
        poruka += "\n↩️ Za povratak na prethodni korak pošaljite 0."
        print(f"[HANDLER] {sender}: Ažurirano stanje na step 2. Šaljem listu termina.") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, poruka) # ⬅️ AWAIT
    except Exception as e:
        print(f"[ERROR] handle_step_1: {e}") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, "⚠️ Došlo je do greške. Molimo pokušajte ponovno.") # ⬅️ AWAIT

async def handle_step_2(sender, incoming_msg, salon_id):
    print(f"[HANDLER] {sender}: ulazak u handle_step_2 (step 2) sa porukom: {incoming_msg}") # ⬅️ PRINT
    try:
        if user_state[sender].get("processing"): 
            print("[HANDLER] Korisnik je već u obradi, ignoriram poruku.") # ⬅️ PRINT
            return
        user_state[sender]["processing"] = True
        izbor = int(incoming_msg)
        termin_map = user_state[sender].get("termin_map", {})
        if izbor not in termin_map:
            print(f"[HANDLER] {sender}: Nevaljan broj termina: {izbor}") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Molimo unesite obični broj(npr. 3 ili 4) koji se nalazi pored termina u emojiju.Niste poslali valjani broj termina. Molimo pokušajte ponovno.") # ⬅️ AWAIT
            user_state[sender]["processing"] = False
            return
            
        datum, od, do = termin_map[izbor]
        service_id = user_state[sender]["service_id"]
        
        print(f"[DB-ASYNC] Poziv run_in_threadpool za book_appointment_in_firestore: {datum} {od}-{do}.") # ⬅️ PRINT
        # Poziv sinkrone funkcije u thread poolu
        uspjeh = await run_in_threadpool(book_appointment_in_firestore, salon_id, datum, od, do, sender, service_id)
        
        if uspjeh:
            print(f"[HANDLER] {sender}: Rezervacija USPJEŠNA.") # ⬅️ PRINT
            usluga_naziv = get_service_name(salon_id, service_id)
            poruka = (
                        f"✅ *Rezervacija uspješna!*\n\n"
                        f"{formatiraj_datum(datum)}\n"
                        f"⏰ Vrijeme: {od} - {do}\n"
                        f"💇 Usluga: {usluga_naziv} \n\n"
                        f"⚠️ Napomena: Ako želite promijeniti termin, prvo morate otkazati postojeću rezervaciju.\n"
                        f"ℹ️ Za otkazivanje pošaljite poruku: *otkaži*.\n"
                        f"↩️ Za novu rezervaciju, pošaljite *termin*."
            )
            await posalji_tekst_poruku(sender, poruka) # ⬅️ AWAIT
        else:
            print(f"[HANDLER] {sender}: Rezervacija NEUSPJEŠNA (termin zauzet/greška).") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "⚠️ Termin više nije slobodan. Pokušajte drugi termin.") # ⬅️ AWAIT
            
        user_state[sender]["step"] = 0
        user_state[sender]["processing"] = False
    except ValueError:
        print(f"[HANDLER] {sender}: Greška: Nije broj.") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, "🔁 Molimo unesite obični broj(npr. 3 ili 4) koji se nalazi pored termina u emojiju.Niste poslali valjani broj termina. Molimo pokušajte ponovno.") # ⬅️ AWAIT
        user_state[sender]["processing"] = False
    except Exception as e:
        print(f"[ERROR] handle_step_2: {e}") # ⬅️ PRINT
        user_state[sender]["processing"] = False
        await posalji_tekst_poruku(sender, "🔁 Pogreška. Molimo pokušajte ponovno.") # ⬅️ AWAIT

# ----------------- CANCEL HANDLERS (SVE SADA ASYNC) ----------------- #

async def handle_cancel(sender):
    print(f"[HANDLER] {sender}: ulazak u handle_cancel (step cancel_select)") # ⬅️ PRINT
    try:
        rezervacije = []
        print("[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje salona za otkazivanje.") # ⬅️ PRINT
        saloni = await run_in_threadpool(lambda: list(db.collection("saloni").stream()))

        for salon in saloni:
            salon_id = salon.id
            naziv_salona = salon.to_dict().get("naziv", "Salon")
            # get_user_reservations poziva firestore unutra, pa ga treba u run_in_threadpool
            print(f"[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje rezervacija za {sender} u salonu {salon_id}.") # ⬅️ PRINT
            rez_salon = await run_in_threadpool(get_user_reservations, sender, salon_id)
            for r in rez_salon:
                rezervacije.append({
                    "salon_id": salon_id,
                    "salon_naziv": naziv_salona,
                    **r
                })

        if not rezervacije:
            print(f"[HANDLER] {sender}: Nema aktivnih rezervacija.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "ℹ️ Trenutno nemate aktivnih rezervacija za otkazivanje.") # ⬅️ AWAIT
            return

        poruka = "🛑 Pošaljite *broj termina* koji želite otkazati:\n\n"
        cancel_map = {}
        for idx, rez in enumerate(rezervacije, start=1):
            datum = formatiraj_datum(rez["datum"])
            # OPREZ: get_service_name poziva get_salon_services, pa ga treba u threadpool
            print(f"[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje naziva usluge za rezervaciju {idx}.") # ⬅️ PRINT
            usluga_naziv = await run_in_threadpool(get_service_name, rez['salon_id'], rez['usluga_id'])
            poruka += (
                f"{broj_u_emoji(idx)} *{datum}*\n"
                f"   ⏰ Vrijeme: {rez['od']} - {rez['do']}\n"
                f"   💇 Usluga: {usluga_naziv}\n"
                f"   🏢 Salon: {rez['salon_naziv']}\n\n"
            )
            cancel_map[idx] = rez

        poruka += "↩️ Za povratak pošaljite 0."
        user_state[sender].update({"step": "cancel_select", "cancel_map": cancel_map})
        print(f"[HANDLER] {sender}: Ažurirano stanje na step cancel_select. Šaljem listu za otkazivanje.") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, poruka) # ⬅️ AWAIT

    except Exception as e:
        print(f"[ERROR] handle_cancel: {e}") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, "⚠️ Došlo je do greške pri prikazu rezervacija. Molimo pokušajte ponovno.") # ⬅️ AWAIT

async def handle_cancel_select(sender, incoming_msg):
    print(f"[HANDLER] {sender}: ulazak u handle_cancel_select sa porukom: {incoming_msg}") # ⬅️ PRINT
    try:
        if incoming_msg == "0":
            print(f"[HANDLER] {sender}: Povratak na step 0.") # ⬅️ PRINT
            user_state[sender]["step"] = 0
            await handle_select_salon(sender) # ⬅️ AWAIT
            return

        if not incoming_msg.isdigit():
            print(f"[HANDLER] {sender}: Nije broj.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Molimo pošaljite valjani broj rezervacije za otkazivanje.") # ⬅️ AWAIT
            return

        odabrani_broj = int(incoming_msg)
        cancel_map = user_state[sender].get("cancel_map", {})

        if odabrani_broj not in cancel_map:
            print(f"[HANDLER] {sender}: Nevaljan broj rezervacije: {odabrani_broj}") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Niste poslali valjani broj rezervacije. Pokušajte ponovno.") # ⬅️ AWAIT
            return

        rez = cancel_map[odabrani_broj]
        salon_id = rez["salon_id"]
        
        print(f"[DB-ASYNC] Poziv run_in_threadpool za cancel_reservation_by_number: {rez['termin_broj']}") # ⬅️ PRINT
        # Poziv sinkrone funkcije u thread poolu
        uspjeh = await run_in_threadpool(cancel_reservation_by_number, salon_id, rez["termin_broj"])

        if uspjeh:
            print(f"[HANDLER] {sender}: Otkazivanje USPJEŠNO.") # ⬅️ PRINT
            # OPREZ: get_service_name poziva get_salon_services, pa ga treba u threadpool
            print(f"[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje naziva usluge za poruku otkazivanja.") # ⬅️ PRINT
            usluga_naziv = await run_in_threadpool(get_service_name, salon_id, rez['usluga_id'])
            poruka = (
                f"✅ *Uspješno otkazano!*\n\n"
                f"{formatiraj_datum(rez['datum'])}\n"
                f"⏰ Vrijeme: {rez['od']} - {rez['do']}\n"
                f"💇 Usluga: {usluga_naziv}\n"
                f"🏢 Salon: {rez['salon_naziv']}\n\n"
                f"🔁 Za otkazivanje još neke rezervacije pošaljite *'otkazi'*, "
                f"za novu rezervaciju pošaljite *termin*."
            )
            await posalji_tekst_poruku(sender, poruka) # ⬅️ AWAIT
        else:
            print(f"[HANDLER] {sender}: Otkazivanje NEUSPJEŠNO.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "⚠️ Došlo je do greške pri otkazivanju termina.") # ⬅️ AWAIT

        user_state[sender]["step"] = 0
        user_state[sender].pop("cancel_map", None)

    except Exception as e:
        print(f"[ERROR] handle_cancel_select: {e}") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, "⚠️ Pogreška. Molimo pokušajte ponovno.") # ⬅️ AWAIT


# ----------------- WEBHOOK ----------------- #

@app.post("/webhook/")
async def webhook(request: Request):
    print("\n--- WEBHOOK ULAZ ---") # ⬅️ PRINT
    global user_state
    
    # Prva I/O operacija mora biti await
    data = await request.json() 
    print("[DEBUG] Primljeni webhook podaci (skraćeno):", json.dumps(data, indent=2)[:500] + "...") # ⬅️ PRINT
    
    # ⚠️ Sinkrona funkcija koja se treba izvršiti u thread poolu
    print("[DEBUG] Poziv run_in_threadpool za ocisti_zastarjela_stanja.") # ⬅️ PRINT
    await run_in_threadpool(ocisti_zastarjela_stanja)
    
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
    
    if sender not in user_state: 
        user_state[sender] = {"step": 0, "timestamp": time()}
        print(f"[DEBUG] Inicijalizacija novog stanja za {sender}: step 0.") # ⬅️ PRINT
    else: 
        user_state[sender]["timestamp"] = time()
    
    print(f"[DEBUG] Trenutni step za {sender}: {user_state[sender].get('step', 0)}") # ⬅️ PRINT
    step = user_state[sender].get("step", 0)

    # ⚠️ Sinkrona funkcija koja se treba izvršiti u thread poolu
    print("[DB-ASYNC] Poziv run_in_threadpool za dohvaćanje salona za provjeru.") # ⬅️ PRINT
    salons = await run_in_threadpool(lambda: list(db.collection("saloni").stream()))
    
    if not salons:
        print("[DEBUG] Nema salona. Šaljem grešku.") # ⬅️ PRINT
        await posalji_tekst_poruku(sender, "⚠️ Trenutno nema dostupnih salona.") # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- OTKAZIVANJE ---
    if incoming_msg in ["otkaži", "otkazi"]:
        print(f"[DEBUG] Preusmjeravanje na handle_cancel.") # ⬅️ PRINT
        await handle_cancel(sender) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    if step == "cancel_select":
        print(f"[DEBUG] Ulazak u cancel_select logiku.") # ⬅️ PRINT
        await handle_cancel_select(sender, incoming_msg) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- ODABIR SALONA ---
    if step == 0 or incoming_msg == "termin": # Dodana "termin" za novi start
        print(f"[DEBUG] Preusmjeravanje na handle_select_salon (step 0/termin).") # ⬅️ PRINT
        await handle_select_salon(sender) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    if step == 1:
        print(f"[DEBUG] Ulazak u odabir salona (step 1). Poruka: {incoming_msg}") # ⬅️ PRINT
        if incoming_msg == "0":
            user_state[sender]["step"] = 0
            print(f"[DEBUG] Povratak na step 0.") # ⬅️ PRINT
            await handle_select_salon(sender) # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        if not incoming_msg.isdigit():
            print(f"[DEBUG] Nevaljan unos. Šaljem uputu.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Mlimo unesite obični broj(npr. 1 ili 2) koji se nalazi u emojiju.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        odabrani_broj = int(incoming_msg)
        salon_map = user_state[sender].get("salon_map", {})
        if odabrani_broj not in salon_map:
            print(f"[DEBUG] Nevaljan broj salona.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Niste poslali valjani broj. Molimo pokušajte ponovno.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        salon_id = salon_map[odabrani_broj]
        user_state[sender]["salon_id"] = salon_id
        print(f"[DEBUG] Odabran salon: {salon_id}. Preusmjeravanje na odabir usluge.") # ⬅️ PRINT
        await handle_select_service(sender, salon_id) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- ODABIR USLUGE ---
    if step == 2.5:
        print(f"[DEBUG] Ulazak u odabir usluge (step 2.5). Poruka: {incoming_msg}") # ⬅️ PRINT
        if incoming_msg == "0":
            user_state[sender]["step"] = 0
            print(f"[DEBUG] Povratak na step 0.") # ⬅️ PRINT
            await handle_select_salon(sender) # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        if not incoming_msg.isdigit():
            print(f"[DEBUG] Nevaljan unos. Šaljem uputu.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Molimo uneste obični broj(npr.1 ili 2) koji se nalazi u emojiju.\n↩️ Za povratak na prethodni korak pošaljite 0.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        odabrani_broj = int(incoming_msg)
        service_map = user_state[sender].get("service_map", {})
        if odabrani_broj not in service_map:
            print(f"[DEBUG] Nevaljan broj usluge.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Niste poslali valjani broj usluge. Molimo pokušajte ponovno.\n↩️ Za povratak na prethodni korak pošaljite 0.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")
        service_id = service_map[odabrani_broj]
        user_state[sender]["service_id"] = service_id
        user_state[sender]["step"] = 3
        print(f"[DEBUG] Odabrana usluga: {service_id}. Preusmjeravanje na odabir termina.") # ⬅️ PRINT
        await handle_step_1(sender, user_state[sender]["salon_id"]) # ⬅️ AWAIT
        return Response(content="", media_type="application/xml")

    # --- ODABIR TERMINA ---
    if step == 2:
        print(f"[DEBUG] Ulazak u odabir termina (step 2). Poruka: {incoming_msg}") # ⬅️ PRINT
        if incoming_msg == "0":
            salon_id = user_state[sender]["salon_id"]
            # ⚠️ Sinkrona funkcija koja se treba izvršiti u thread poolu
            print("[DB-ASYNC] Poziv run_in_threadpool za provjeru broja usluga za povratak.") # ⬅️ PRINT
            usluge = await run_in_threadpool(get_salon_services, salon_id)

            if len(usluge) == 1:
                user_state[sender]["step"] = 0
                print(f"[DEBUG] Povratak na step 0 (samo 1 usluga).") # ⬅️ PRINT
                await handle_select_salon(sender) # ⬅️ AWAIT
            else:
                user_state[sender]["step"] = 2.5
                print(f"[DEBUG] Povratak na step 2.5 (više usluga).") # ⬅️ PRINT
                await handle_select_service(sender, salon_id) # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")

        if not incoming_msg.isdigit():
            print(f"[DEBUG] Nevaljan unos. Šaljem uputu.") # ⬅️ PRINT
            await posalji_tekst_poruku(sender, "🔁 Molimo unesite obični broj(npr.3 ili 14) koji se nalazi pored termina u emojiju.\n↩️ Za povratak na prethodni korak pošaljite 0.") # ⬅️ AWAIT
            return Response(content="", media_type="application/xml")

        print(f"[DEBUG] Preusmjeravanje na handle_step_2 za rezervaciju.") # ⬅️ PRINT
        await handle_step_2(sender, incoming_msg, user_state[sender]["salon_id"]) # ⬅️ AWAIT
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
