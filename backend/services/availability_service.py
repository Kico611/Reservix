import logging
from datetime import datetime, timedelta, date

logger = logging.getLogger(__name__)


def termin_u_pauzi(poc, trajanje_min, pauze):
    kraj = poc + timedelta(minutes=trajanje_min)
    for p in pauze:
        p_od = datetime.strptime(p["od"], "%H:%M")
        p_do = datetime.strptime(p["do"], "%H:%M")
        # provjeri preklapanje
        if poc < p_do and kraj > p_od:
            return True
    return False


def generiraj_slobodne_termini(pocetak, kraj, zauzeti, trajanje, pauze=None, datum=None):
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

        # Preskakanje termina koji su preblizu sada samo za današnji dan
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


class AvailabilityService:

    def __init__(
        self,
        schedule_repository,
        salon_repository
    ):
        self.schedule_repository = schedule_repository
        self.salon_repository = salon_repository

    def get_appointments(self, salon_id, service_id=None):

        appointments = []

        try:
            usluge = {
                u["id"]: u
                for u in self.salon_repository.get_salon_services(
                    salon_id
                )
            }

            trajanje = usluge.get(
                service_id, {}
            ).get("trajanje", 30)

            today = date.today()

            raspored = self.schedule_repository.get_schedule(
                salon_id
            )

            for data in raspored:

                datum_str = data["datum"]

                try:
                    datum_obj = datetime.strptime(
                        datum_str, "%Y-%m-%d"
                    ).date()

                except ValueError:
                    continue

                if datum_obj < today:
                    continue

                pocetak = data.get("pocetak_rada", "09:00")
                kraj = data.get("kraj_rada", "17:00")
                zauzeti = data.get("zauzeti_termini", [])
                pauze = data.get("pauze", [])

                slobodni = generiraj_slobodne_termini(
                    pocetak,
                    kraj,
                    zauzeti,
                    trajanje,
                    pauze=pauze,
                    datum=datum_obj
                )

                if slobodni:
                    appointments.append({
                        "datum": datum_str,
                        "termini": slobodni
                    })

        except Exception as e:
            logger.error(
                "Pogreška pri izračunu dostupnih termina: %s",
                type(e).__name__
            )

        return appointments
