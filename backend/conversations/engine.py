import logging

from fastapi.concurrency import run_in_threadpool

from conversations.states import ConversationState

logger = logging.getLogger(__name__)


class ConversationEngine:

    def __init__(
        self,
        session_store,
        handlers,
        salon_repository,
        send_text
    ):
        self.session_store = session_store
        self.handlers = handlers
        self.salon_repository = salon_repository
        self.send_text = send_text

    async def process_message(self, sender, incoming_msg):

        self.session_store.cleanup_expired()

        incoming_msg = (incoming_msg or "").strip().lower()

        self.session_store.touch(sender)
        step = self.session_store.get_state(sender)

        logger.debug("Trenutno stanje razgovora: %s", step.value)

        salons = await run_in_threadpool(
            self.salon_repository.get_all_salons
        )

        if not salons:
            await self.send_text(
                sender,
                "⚠️ Trenutno nema dostupnih salona."
            )
            return

        # Otkazivanje rezervacije
        if incoming_msg in ("otkaži", "otkazi"):
            await self.handlers.show_reservations(sender)
            return

        if step == ConversationState.SELECT_CANCELLATION:
            await self.handlers.cancel_reservation(
                sender, incoming_msg
            )
            return

        # Početak rezervacijskog procesa
        if step == ConversationState.IDLE or incoming_msg == "termin":
            await self.handlers.show_salons(sender)
            return

        # Usmjeravanje prema trenutnom stanju
        state_handlers = {
            ConversationState.SELECT_SALON: self._select_salon,
            ConversationState.SELECT_SERVICE: self._select_service,
            ConversationState.SELECT_APPOINTMENT: self._select_appointment
        }

        handler = state_handlers.get(step)

        if handler:
            await handler(sender, incoming_msg)

    async def _select_salon(self, sender, incoming_msg):

        session = self.session_store.get_session(sender)

        if incoming_msg == "0":
            self.session_store.set_state(
                sender, ConversationState.IDLE
            )
            await self.handlers.show_salons(sender)
            return

        if not incoming_msg.isdecimal():
            await self.send_text(
                sender,
                "🔁 Molimo unesite obični broj "
                "(npr. 1 ili 2) koji se nalazi u emojiju."
            )
            return

        odabrani_broj = int(incoming_msg)
        salon_map = session.get("salon_map", {})

        if odabrani_broj not in salon_map:
            await self.send_text(
                sender,
                "🔁 Niste poslali valjani broj. "
                "Molimo pokušajte ponovno."
            )
            return

        salon_id = salon_map[odabrani_broj]
        session["salon_id"] = salon_id

        await self.handlers.show_services(
            sender, salon_id
        )

    async def _select_service(self, sender, incoming_msg):

        session = self.session_store.get_session(sender)

        if incoming_msg == "0":
            self.session_store.set_state(
                sender, ConversationState.IDLE
            )
            await self.handlers.show_salons(sender)
            return

        if not incoming_msg.isdecimal():
            await self.send_text(
                sender,
                "🔁 Molimo unesite obični broj "
                "(npr. 1 ili 2) koji se nalazi u emojiju.\n"
                "↩️ Za povratak na prethodni korak pošaljite 0."
            )
            return

        odabrani_broj = int(incoming_msg)
        service_map = session.get("service_map", {})

        if odabrani_broj not in service_map:
            await self.send_text(
                sender,
                "🔁 Niste poslali valjani broj usluge. "
                "Molimo pokušajte ponovno.\n"
                "↩️ Za povratak na prethodni korak pošaljite 0."
            )
            return

        session["service_id"] = service_map[odabrani_broj]

        self.session_store.set_state(
            sender,
            ConversationState.LOADING_APPOINTMENTS
        )

        await self.handlers.show_appointments(
            sender, session["salon_id"]
        )

    async def _select_appointment(self, sender, incoming_msg):

        session = self.session_store.get_session(sender)
        salon_id = session["salon_id"]

        if incoming_msg == "0":

            usluge = await run_in_threadpool(
                self.salon_repository.get_salon_services,
                salon_id
            )

            if len(usluge) == 1:

                self.session_store.set_state(
                    sender, ConversationState.IDLE
                )

                await self.handlers.show_salons(sender)

            else:

                self.session_store.set_state(
                    sender, ConversationState.SELECT_SERVICE
                )

                await self.handlers.show_services(
                    sender, salon_id
                )

            return

        if not incoming_msg.isdecimal():
            await self.send_text(
                sender,
                "🔁 Molimo unesite obični broj "
                "(npr. 3 ili 14) koji se nalazi pored "
                "termina u emojiju.\n"
                "↩️ Za povratak na prethodni korak pošaljite 0."
            )
            return

        await self.handlers.book_appointment(
            sender, incoming_msg, salon_id
        )
