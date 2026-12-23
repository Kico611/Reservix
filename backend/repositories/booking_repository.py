import logging
from datetime import datetime
from time import time
from firebase_admin import firestore

logger = logging.getLogger(__name__)


class BookingRepository:

    def __init__(self, db):
        self.db = db

    def book_appointment(
        self, salon_id, date_str, od, do, user_phone, usluga_id
    ):
        logger.debug("Pokušaj rezerviranja termina.")

        db_ref = self.db.collection("saloni").document(salon_id)
        raspored_ref = db_ref.collection("raspored").document(date_str)
        rezerv_ref = db_ref.collection("rezervacije")

        @firestore.transactional
        def transaction_func(transaction):
            doc = raspored_ref.get(transaction=transaction)

            if not doc.exists:
                logger.warning("Raspored za datum ne postoji.")
                return False

            data = doc.to_dict()
            zauzeti = data.get("zauzeti_termini", [])

            od_dt = datetime.strptime(od, "%H:%M").time()
            do_dt = datetime.strptime(do, "%H:%M").time()

            for z in zauzeti:
                z_od = datetime.strptime(z["od"], "%H:%M").time()
                z_do = datetime.strptime(z["do"], "%H:%M").time()

                if not (do_dt <= z_od or od_dt >= z_do):
                    logger.info("Rezervacija odbijena zbog preklapanja termina.")
                    return False

            novi_termin = {
                "od": od,
                "do": do,
                "rezervirao": user_phone,
                "usluga_id": usluga_id,
            }

            transaction.update(
                raspored_ref,
                {"zauzeti_termini": firestore.ArrayUnion([novi_termin])}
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
            return True

        try:
            transaction = self.db.transaction()
            result = transaction_func(transaction)

            if result:
                logger.info("Rezervacija uspješno kreirana.")

            return result
        except Exception as e:
            logger.error("Pogreška pri rezerviranju: %s", type(e).__name__)
            return False

    def get_user_reservations(self, sender, salon_id):
        logger.debug("Dohvaćanje aktivnih rezervacija.")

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

            logger.debug(
                "Pronađeno aktivnih rezervacija: %s", len(rezervacije)
            )
        except Exception as e:
            logger.error(
                "Pogreška pri dohvaćanju rezervacija: %s", type(e).__name__
            )

        return rezervacije

    def cancel_reservation_by_number(self, salon_id, termin_broj):
        logger.debug("Pokrenuto korisničko otkazivanje rezervacije.")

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

            raspored_ref = (
                self.db.collection("saloni")
                .document(salon_id)
                .collection("raspored")
                .document(datum)
            )

            rasp_doc = raspored_ref.get()

            if rasp_doc.exists:
                zauzeti = rasp_doc.to_dict().get("zauzeti_termini", [])

                novi_zauzeti = [
                    t for t in zauzeti
                    if not (
                        t["od"] == od
                        and t["do"] == do
                        and t["rezervirao"] == data["rezervirao"]
                    )
                ]

                raspored_ref.update({"zauzeti_termini": novi_zauzeti})
                logger.debug("Termin uklonjen iz rasporeda.")

            rezerv_ref.delete()
            logger.info("Rezervacija uspješno otkazana.")
            return True
        except Exception as e:
            logger.error(
                "Pogreška pri korisničkom otkazivanju: %s", type(e).__name__
            )
            return False

    def cancel_reservation_from_admin(
        self, salon_id, rezervirao, od, do, datum
    ):
        logger.debug("Pokrenuto administracijsko otkazivanje rezervacije.")

        salon_ref = self.db.collection("saloni").document(salon_id)
        raspored_ref = salon_ref.collection("raspored").document(datum)
        rezervacije_ref = salon_ref.collection("rezervacije")

        @firestore.transactional
        def transaction_func(transaction):
            rasp_doc = raspored_ref.get(transaction=transaction)

            if not rasp_doc.exists:
                return None

            zauzeti = rasp_doc.to_dict().get("zauzeti_termini", [])

            def matches(termin):
                return (
                    termin.get("rezervirao") == rezervirao
                    and termin.get("od") == od
                    and termin.get("do") == do
                )

            matching_terms = [t for t in zauzeti if matches(t)]

            if len(matching_terms) != 1:
                return None

            target = matching_terms[0]
            matching_reservations = []

            for doc in rezervacije_ref.stream(transaction=transaction):
                data = doc.to_dict()

                if data.get("datum") == datum and matches(data):
                    matching_reservations.append(doc)

            if len(matching_reservations) > 1:
                return None

            novi_zauzeti = [t for t in zauzeti if not matches(t)]

            transaction.update(
                raspored_ref,
                {"zauzeti_termini": novi_zauzeti}
            )

            for doc in matching_reservations:
                transaction.delete(doc.reference)

            return target

        try:
            transaction = self.db.transaction()
            result = transaction_func(transaction)

            if result is not None:
                logger.info("Rezervacija uspješno otkazana preko admin sučelja.")

            return result
        except Exception as e:
            logger.error(
                "Pogreška pri administracijskom otkazivanju: %s", type(e).__name__
            )
            return None
