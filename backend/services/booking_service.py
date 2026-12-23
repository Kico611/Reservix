class BookingService:

    def __init__(self, booking_repository, salon_repository):
        self.booking_repository = booking_repository
        self.salon_repository = salon_repository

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