import logging

logger = logging.getLogger(__name__)


class SalonRepository:

    def __init__(self, db):
        self.db = db

    def get_all_salons(self):
        return [
            {**doc.to_dict(), "id": doc.id}
            for doc in self.db.collection("saloni").stream()
        ]

    def get_salon(self, salon_id):
        doc = (
            self.db.collection("saloni")
            .document(salon_id)
            .get()
        )

        if not doc.exists:
            return None

        return {**doc.to_dict(), "id": doc.id}

    def get_salon_services(self, salon_id):
        try:
            services_ref = (
                self.db.collection("saloni")
                .document(salon_id)
                .collection("usluge")
            )

            return [
                {"id": doc.id, **doc.to_dict()}
                for doc in services_ref.stream()
            ]

        except Exception as e:
            logger.error(
                "Pogreška pri dohvaćanju usluga: %s",
                type(e).__name__
            )
            return []

    def get_service_name(self, salon_id, service_id):
        usluge = self.get_salon_services(salon_id)

        for usluga in usluge:
            if usluga["id"] == service_id:
                return usluga["naziv"]

        return "Usluga"
