import logging
from datetime import datetime, date

logger = logging.getLogger(__name__)


class MaintenanceRepository:

    def __init__(self, db):
        self.db = db

    def cleanup_expired_data(self):

        logger.info("Pokrenuto čišćenje baze.")

        deleted_schedules = 0
        deleted_reservations = 0

        try:
            saloni_ref = self.db.collection("saloni")
            danas = date.today()

            for salon_doc in saloni_ref.stream():

                salon_id = salon_doc.id
                salon_ref = saloni_ref.document(salon_id)

                raspored_ref = salon_ref.collection("raspored")
                rezervacije_ref = salon_ref.collection("rezervacije")

                # Brisanje isteklih rasporeda
                for doc in raspored_ref.stream():

                    try:
                        datum_doc = datetime.strptime(
                            doc.id, "%Y-%m-%d"
                        ).date()

                    except ValueError:
                        continue

                    if datum_doc < danas:

                        raspored_ref.document(doc.id).delete()
                        deleted_schedules += 1

                        logger.info(
                            "Izbrisan raspored %s u salonu %s",
                            doc.id,
                            salon_id
                        )

                # Brisanje isteklih rezervacija
                for rez_doc in rezervacije_ref.stream():

                    rez_data = rez_doc.to_dict()
                    datum_str = rez_data.get("datum")

                    if not datum_str:

                        rezervacije_ref.document(rez_doc.id).delete()
                        deleted_reservations += 1

                        logger.warning(
                            "Izbrisana rezervacija %s bez datuma.",
                            rez_doc.id
                        )

                        continue

                    try:
                        datum_rez = datetime.strptime(
                            datum_str, "%Y-%m-%d"
                        ).date()

                    except ValueError:
                        continue

                    if datum_rez < danas:

                        rezervacije_ref.document(rez_doc.id).delete()
                        deleted_reservations += 1

                        logger.info(
                            "Izbrisana istekla rezervacija %s.",
                            rez_doc.id
                        )

            logger.info(
                "Čišćenje završeno: %s rasporeda, %s rezervacija.",
                deleted_schedules,
                deleted_reservations
            )

        except Exception:
            logger.exception("Pogreška prilikom čišćenja baze.")
            raise

        return {
            "deleted_schedules": deleted_schedules,
            "deleted_reservations": deleted_reservations
        }