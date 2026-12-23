from datetime import datetime
import logging
logger = logging.getLogger(__name__)

def broj_u_emoji(broj):
    emoji_map = {'0':'0️⃣','1':'1️⃣','2':'2️⃣','3':'3️⃣','4':'4️⃣','5':'5️⃣','6':'6️⃣','7':'7️⃣','8':'8️⃣','9':'9️⃣'}
    return ''.join(emoji_map[c] for c in str(broj))

def formatiraj_datum(datum_str):
    dt = datetime.strptime(datum_str, "%Y-%m-%d")
    dani_hr = {"Monday":"Ponedjeljak","Tuesday":"Utorak","Wednesday":"Srijeda","Thursday":"Četvrtak",
               "Friday":"Petak","Saturday":"Subota","Sunday":"Nedjelja"}
    mjeseci_hr = {1:"siječnja",2:"veljače",3:"ožujka",4:"travnja",5:"svibnja",6:"lipnja",
                  7:"srpnja",8:"kolovoza",9:"rujna",10:"listopada",11:"studenoga",12:"prosinca"}
    dan_hr = dani_hr.get(dt.strftime("%A"), dt.strftime("%A"))
    mjesec_hr = mjeseci_hr[dt.month]
    return f"📌{dan_hr}, {dt.day}.{mjesec_hr}"

def formatiraj_listu_termina(broj, termini, salon_naziv=""):
    logger.debug("Generiranje liste slobodnih termina.")
    broj_ispravan = ''.join(c for c in broj if c.isdigit() or c == '-')
    if not broj_ispravan: return "", {}
    broj_ispravan += "@s.whatsapp.net"
    poruka = f"🗓️ Slobodni termini u salonu *{salon_naziv}*\n\n"
    brojac = 1
    termin_map = {}

    for dan in sorted(termini, key=lambda d: d["datum"]):
        datum = dan["datum"]
        termini_dana = sorted(dan["termini"], key=lambda t: t["vrijeme"])
        jutro, popodne = [], []

        for termin in termini_dana:
            sati = int(termin.get("vrijeme","00:00").split(":")[0])
            if sati < 12: jutro.append((brojac, termin))
            else: popodne.append((brojac, termin))
            termin_map[brojac] = (datum, termin["vrijeme"], termin["do"])
            brojac += 1

        poruka += f"*{formatiraj_datum(datum)}*\n"

        def ispisi_termini(lista):
            redovi = []
            for i in range(0, len(lista), 3):
                chunk = lista[i:i+3]
                redovi.append(', '.join(f'{broj_u_emoji(n)} {t["vrijeme"]}' for n,t in chunk))
            return '\n'.join(redovi) + '\n'

        if jutro: poruka += "☀️ Jutro:\n" + ispisi_termini(jutro)
        if popodne: poruka += "🌙 Popodne:\n" + ispisi_termini(popodne)
        poruka += "\n"

    poruka += "➡️ Pošalji *broj termina* kojeg želiš rezervirati\nℹ️ Ako želite otkazati termin, pošaljite *otkazi* ili *otkaži*."
    return poruka, termin_map