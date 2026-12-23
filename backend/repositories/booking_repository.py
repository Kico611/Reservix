from datetime import datetime
from time import time
from firebase_admin import firestore


class BookingRepository:

    def __init__(self, db):
        self.db = db

    def book_appointment(
        self, salon_id, date_str, od, do, user_phone, usluga_id
    ):
        print(
            f"[DB-SINK-TRANS] Pokušaj rezervacije termina "
            f"{od}-{do} na {date_str} za {user_phone}"
        )

        db_ref = self.db.collection("saloni").document(salon_id)
        raspored_ref = db_ref.collection("raspored").document(date_str)
        rezerv_ref = db_ref.collection("rezervacije")

        @firestore.transactional
        def transaction_func(transaction):

            doc = raspored_ref.get(transaction=transaction)

            if not doc.exists:
                print("[DB-SINK-TRANS] Raspored za datum ne postoji.")
                return False

            data = doc.to_dict()
            zauzeti = data.get("zauzeti_termini", [])

            od_dt = datetime.strptime(od, "%H:%M").time()
            do_dt = datetime.strptime(do, "%H:%M").time()

            for z in zauzeti:
                z_od = datetime.strptime(z["od"], "%H:%M").time()
                z_do = datetime.strptime(z["do"], "%H:%M").time()

                if not (do_dt <= z_od or od_dt >= z_do):
                    print("[DB-SINK-TRANS] Preklapanje termina.")
                    return False

            novi_termin = {
                "od": od,
                "do": do,
                "rezervirao": user_phone,
                "usluga_id": usluga_id,
            }

            transaction.update(
                raspored_ref,
                {
                    "zauzeti_termini": firestore.ArrayUnion(
                        [novi_termin]
                    )
                }
            )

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

            print(
                f"[DB-SINK-TRANS] Uspješna rezervacija. "
                f"Termin broj: {termin_broj}"
            )

            return True

        try:
            transaction = self.db.transaction()
            return transaction_func(transaction)

        except Exception as e:
            print(f"[ERROR] book_appointment: {e}")
            return False

    def get_user_reservations(self, sender, salon_id):

        print(
            f"[DB-SINK] Dohvaćanje rezervacija za korisnika: "
            f"{sender} u salonu {salon_id}"
        )

        rezervacije = []

        try:
            rezerv_ref = (
                self.db.collection("saloni")
                .document(salon_id)
                .collection("rezervacije")
            )

            for doc in rezerv_ref.stream():

                data = doc.to_dict()

                if data.get("rezervirao") == sender:

                    datum_obj = datetime.strptime(
                        data["datum"], "%Y-%m-%d"
                    ).date()

                    od_time = datetime.strptime(
                        data["od"], "%H:%M"
                    ).time()

                    sada = datetime.now()

                    if (
                        datum_obj > sada.date()
                        or (
                            datum_obj == sada.date()
                            and od_time > sada.time()
                        )
                    ):
                        rezervacije.append(data)

            print(
                f"[DB-SINK] Pronađeno "
                f"{len(rezervacije)} aktivnih rezervacija."
            )

        except Exception as e:
            print(f"[ERROR] get_user_reservations: {e}")

        return rezervacije

    def cancel_reservation_by_number(self, salon_id, termin_broj):

        print(
            f"[DB-SINK] Otkazivanje rezervacije broj: "
            f"{termin_broj}"
        )

        try:
            rezerv_ref = (
                self.db.collection("saloni")
                .document(salon_id)
                .collection("rezervacije")
                .document(str(termin_broj))
            )

            rez_doc = rezerv_ref.get()

            if not rez_doc.exists:
                return False

            data = rez_doc.to_dict()

            datum = data["datum"]
            od = data["od"]
            do = data["do"]

            # Uklanjanje termina iz rasporeda
            raspored_ref = (
                self.db.collection("saloni")
                .document(salon_id)
                .collection("raspored")
                .document(datum)
            )

            rasp_doc = raspored_ref.get()

            if rasp_doc.exists:

                zauzeti = rasp_doc.to_dict().get(
                    "zauzeti_termini", []
                )

                novi_zauzeti = [
                    t for t in zauzeti
                    if not (
                        t["od"] == od
                        and t["do"] == do
                        and t["rezervirao"] == data["rezervirao"]
                    )
                ]

                raspored_ref.update({
                    "zauzeti_termini": novi_zauzeti
                })

                print(
                    f"[DB-SINK] Termin uklonjen "
                    f"iz rasporeda za {datum}."
                )

            # Brisanje rezervacije
            rezerv_ref.delete()

            print(
                f"[DB-SINK] Rezervacija {termin_broj} obrisana."
            )

            return True

        except Exception as e:
            print(f"[ERROR] cancel_reservation_by_number: {e}")
            return False