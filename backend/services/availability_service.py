from datetime import datetime, timedelta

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