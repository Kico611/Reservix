import logging

from fastapi.concurrency import run_in_threadpool
from messages.formatters import formatiraj_datum

logger = logging.getLogger(__name__)


class BookingService:

    def __init__(
        self,
        booking_repository,
        salon_repository,
        send_text=None
    ):
        self.booking_repository = booking_repository
        self.salon_repository = salon_repository
        self.send_text = send_text

    def book_appointment(
        self, salon_id, datum, od, do, sender, service_id
    ):
        return self.booking_repository.book_appointment(
            salon_id,
            datum,
            od,
            do,
            sender,
            service_id
        )

    def get_user_reservations(self, sender):

        rezervacije = []
        saloni = self.salon_repository.get_all_salons()

        for salon in saloni:

            salon_id = salon["id"]
            naziv_salona = salon.get("naziv", "Salon")

            rez_salon = (
                self.booking_repository.get_user_reservations(
                    sender,
                    salon_id
                )
            )

            for rez in rez_salon:
                rezervacije.append({
                    "salon_id": salon_id,
                    "salon_naziv": naziv_salona,
                    **rez
                })

        return rezervacije

    def cancel_reservation(self, salon_id, termin_broj):

        return self.booking_repository.cancel_reservation_by_number(
            salon_id,
            termin_broj
        )

    async def cancel_reservation_from_admin(
        self, salon_id, rezervirao, od, do, datum
    ):
        target = await run_in_threadpool(
            self.booking_repository.cancel_reservation_from_admin,
            salon_id,
            rezervirao,
            od,
            do,
            datum
        )

        if target is None:
            return False

        try:
            usluga_id = target.get("usluga_id", "")

            usluga_naziv = await run_in_threadpool(
                self.salon_repository.get_service_name,
                salon_id,
                usluga_id
            )

            salon = await run_in_threadpool(
                self.salon_repository.get_salon,
                salon_id
            )

            salon_naziv = (
                salon.get("naziv", "Salon")
                if salon else "Salon"
            )

            poruka = (
                "⚠️ Žao nam je, ali tvoj termin je otkazan.\n\n"
                f"{formatiraj_datum(datum)}\n"
                f"⏰ Vrijeme: {od} - {do}\n"
                f"💇 Usluga: {usluga_naziv}\n"
                f"🏢 Salon: {salon_naziv}\n\n"
                "🙏 Hvala na razumijevanju!"
            )

            if self.send_text is not None:

                poslano = await self.send_text(
                    rezervirao,
                    poruka
                )

                if not poslano:
                    logger.warning(
                        "Rezervacija otkazana, "
                        "ali obavijest nije poslana."
                    )

            else:
                logger.warning(
                    "WhatsApp klijent nije konfiguriran."
                )

        except Exception:
            logger.exception(
                "Pogreška pri pripremi ili slanju obavijesti."
            )

        return True