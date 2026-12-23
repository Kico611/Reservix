import logging

from fastapi.concurrency import run_in_threadpool

from conversations.states import ConversationState
from messages.formatters import (
    broj_u_emoji,
    formatiraj_datum,
    formatiraj_listu_termina,
)

logger = logging.getLogger(__name__)


class ConversationHandlers:

    def __init__(
        self,
        session_store,
        salon_repository,
        availability_service,
        booking_service,
        send_text,
    ):
        self.session_store = session_store
        self.salon_repository = salon_repository
        self.availability_service = availability_service
        self.booking_service = booking_service
        self.send_text = send_text

    async def show_salons(self, sender):
        logger.debug("Prikaz salona.")

        salons = await run_in_threadpool(
            self.salon_repository.get_all_salons
        )

        poruka = "🏢 Odaberite salon:\n\n"
        salon_map = {}

        for i, salon in enumerate(salons, 1):
            poruka += f"{broj_u_emoji(i)} {salon.get('naziv', 'Salon')}\n"
            salon_map[i] = salon["id"]

        self.session_store.set_state(sender, ConversationState.SELECT_SALON)
        self.session_store.get_session(sender)["salon_map"] = salon_map

        await self.send_text(sender, poruka)

    async def show_services(self, sender, salon_id):
        logger.debug("Prikaz usluga.")

        usluge = await run_in_threadpool(
            self.salon_repository.get_salon_services, salon_id
        )

        if not usluge:
            await self.send_text(sender, "⚠️ Trenutno nema dostupnih usluga.")
            return

        if len(usluge) == 1:
            self.session_store.get_session(sender)["service_id"] = usluge[0]["id"]
            self.session_store.set_state(
                sender, ConversationState.LOADING_APPOINTMENTS
            )
            await self.show_appointments(sender, salon_id)
            return

        poruka = "✂️ Odaberite uslugu:\n\n"
        service_map = {}

        for i, usluga in enumerate(usluge, 1):
            poruka += f"{broj_u_emoji(i)} {usluga['naziv']} ({usluga['cijena']} KM)\n"
            service_map[i] = usluga["id"]

        self.session_store.set_state(sender, ConversationState.SELECT_SERVICE)
        self.session_store.get_session(sender)["service_map"] = service_map

        poruka += "\n↩️ Za povratak na prethodni korak pošaljite 0."
        await self.send_text(sender, poruka)

    async def show_appointments(self, sender, salon_id):
        logger.debug("Prikaz slobodnih termina.")

        try:
            service_id = self.session_store.get_session(sender)["service_id"]

            termini = await run_in_threadpool(
                self.availability_service.get_appointments, salon_id, service_id
            )

            if not termini:
                await self.send_text(
                    sender,
                    "🙂 Hej! Trenutno nema slobodnih termina za odabrani salon.\n\n"
                    "🔁 Molimo pokušajte kasnije ili odaberite drugi salon.\n"
                    "💬 Za izbor drugog salona, pošaljite poruku: 'termin'.\n"
                    "✨ Hvala na strpljenju!",
                )
                self.session_store.set_state(sender, ConversationState.IDLE)
                return

            salon = await run_in_threadpool(
                self.salon_repository.get_salon, salon_id
            )
            salon_naziv = salon.get("naziv", "Salon") if salon else ""

            poruka, termin_map = formatiraj_listu_termina(
                sender, termini, salon_naziv
            )
            self.session_store.set_state(
                sender, ConversationState.SELECT_APPOINTMENT
            )
            self.session_store.get_session(sender)["termin_map"] = termin_map

            poruka += "\n↩️ Za povratak na prethodni korak pošaljite 0."
            await self.send_text(sender, poruka)

        except Exception as e:
            logger.error("Pogreška pri dohvaćanju termina: %s", type(e).__name__)

            self.session_store.set_state(
                sender, ConversationState.IDLE
            )

            await self.send_text(
                sender,
                "⚠️ Došlo je do greške. Molimo pokušajte ponovno."
            )

    async def book_appointment(self, sender, incoming_msg, salon_id):
        logger.debug("Obrada rezervacije.")

        session = self.session_store.get_session(sender)
        if session.get("processing"):
            logger.debug("Poruka je već u obradi.")
            return

        session["processing"] = True
        invalid_message = (
            "🔁 Molimo unesite obični broj(npr. 3 ili 4) koji se nalazi "
            "pored termina u emojiju.Niste poslali valjani broj termina. "
            "Molimo pokušajte ponovno."
        )

        try:
            izbor = int(incoming_msg)
            termin_map = session.get("termin_map", {})

            if izbor not in termin_map:
                await self.send_text(sender, invalid_message)
                return

            datum, od, do = termin_map[izbor]
            service_id = session["service_id"]

            uspjeh = await run_in_threadpool(
                self.booking_service.book_appointment,
                salon_id, datum, od, do, sender, service_id,
            )

            if uspjeh:
                usluga_naziv = await run_in_threadpool(
                    self.salon_repository.get_service_name, salon_id, service_id
                )
                poruka = (
                    "✅ *Rezervacija uspješna!*\n\n"
                    f"{formatiraj_datum(datum)}\n"
                    f"⏰ Vrijeme: {od} - {do}\n"
                    f"💇 Usluga: {usluga_naziv} \n\n"
                    "⚠️ Napomena: Ako želite promijeniti termin, prvo morate "
                    "otkazati postojeću rezervaciju.\n"
                    "ℹ️ Za otkazivanje pošaljite poruku: *otkaži*.\n"
                    "↩️ Za novu rezervaciju, pošaljite *termin*."
                )
                await self.send_text(sender, poruka)
            else:
                await self.send_text(
                    sender, "⚠️ Termin više nije slobodan. Pokušajte drugi termin."
                )

            self.session_store.set_state(sender, ConversationState.IDLE)

        except ValueError:
            await self.send_text(sender, invalid_message)

        except Exception as e:
            logger.error("Pogreška pri rezerviranju termina: %s", type(e).__name__)
            await self.send_text(sender, "🔁 Pogreška. Molimo pokušajte ponovno.")

        finally:
            session["processing"] = False

    async def show_reservations(self, sender):
        logger.debug("Prikaz rezervacija.")

        try:
            rezervacije = await run_in_threadpool(
                self.booking_service.get_user_reservations, sender
            )

            if not rezervacije:
                await self.send_text(
                    sender, "ℹ️ Trenutno nemate aktivnih rezervacija za otkazivanje."
                )
                return

            poruka = "🛑 Pošaljite *broj termina* koji želite otkazati:\n\n"
            cancel_map = {}

            for idx, rez in enumerate(rezervacije, start=1):
                datum = formatiraj_datum(rez["datum"])
                usluga_naziv = await run_in_threadpool(
                    self.salon_repository.get_service_name,
                    rez["salon_id"], rez["usluga_id"],
                )
                poruka += (
                    f"{broj_u_emoji(idx)} *{datum}*\n"
                    f"   ⏰ Vrijeme: {rez['od']} - {rez['do']}\n"
                    f"   💇 Usluga: {usluga_naziv}\n"
                    f"   🏢 Salon: {rez['salon_naziv']}\n\n"
                )
                cancel_map[idx] = rez

            poruka += "↩️ Za povratak pošaljite 0."
            self.session_store.set_state(
                sender, ConversationState.SELECT_CANCELLATION
            )
            self.session_store.get_session(sender)["cancel_map"] = cancel_map

            await self.send_text(sender, poruka)

        except Exception as e:
            logger.error("Pogreška pri prikazu rezervacija: %s", type(e).__name__)
            await self.send_text(
                sender,
                "⚠️ Došlo je do greške pri prikazu rezervacija. Molimo pokušajte ponovno.",
            )

    async def cancel_reservation(self, sender, incoming_msg):
        logger.debug("Obrada otkazivanja.")

        try:
            if incoming_msg == "0":
                self.session_store.set_state(sender, ConversationState.IDLE)
                await self.show_salons(sender)
                return

            if not incoming_msg.isdigit():
                await self.send_text(
                    sender, "🔁 Molimo pošaljite valjani broj rezervacije za otkazivanje."
                )
                return

            odabrani_broj = int(incoming_msg)
            cancel_map = self.session_store.get_session(sender).get("cancel_map", {})

            if odabrani_broj not in cancel_map:
                await self.send_text(
                    sender, "🔁 Niste poslali valjani broj rezervacije. Pokušajte ponovno."
                )
                return

            rez = cancel_map[odabrani_broj]
            salon_id = rez["salon_id"]

            uspjeh = await run_in_threadpool(
                self.booking_service.cancel_reservation, salon_id, rez["termin_broj"]
            )

            if uspjeh:
                usluga_naziv = await run_in_threadpool(
                    self.salon_repository.get_service_name, salon_id, rez["usluga_id"]
                )
                poruka = (
                    "✅ *Uspješno otkazano!*\n\n"
                    f"{formatiraj_datum(rez['datum'])}\n"
                    f"⏰ Vrijeme: {rez['od']} - {rez['do']}\n"
                    f"💇 Usluga: {usluga_naziv}\n"
                    f"🏢 Salon: {rez['salon_naziv']}\n\n"
                    "🔁 Za otkazivanje još neke rezervacije pošaljite *'otkazi'*, "
                    "za novu rezervaciju pošaljite *termin*."
                )
                await self.send_text(sender, poruka)
            else:
                await self.send_text(
                    sender, "⚠️ Došlo je do greške pri otkazivanju termina."
                )

            self.session_store.set_state(sender, ConversationState.IDLE)
            self.session_store.get_session(sender).pop("cancel_map", None)

        except Exception as e:
            logger.error("Pogreška pri otkazivanju termina: %s", type(e).__name__)
            await self.send_text(sender, "⚠️ Pogreška. Molimo pokušajte ponovno.")
