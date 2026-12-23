from core.config import (
    get_whapi_token,
    WHAPI_BASE_URL,
    WHAPI_TIMEOUT
)
import json
import httpx

async def posalji_tekst_poruku(broj, poruka):
    WHAPI_TOKEN = get_whapi_token()
    print(f"[DEBUG-SEND] Pokušaj slanja poruke na {broj}. Sadržaj: {poruka[:50]}...") # ⬅️ PRINT
    try:
        broj_ispravan = ''.join(c for c in broj if c.isdigit() or c == '-')
        if not broj_ispravan: 
            print("[ERROR] Broj je neispravan.") # ⬅️ PRINT
            return False
        broj_ispravan += "@s.whatsapp.net"
        payload_dict = {"to": broj_ispravan, "body": poruka}
        payload = json.dumps(payload_dict, ensure_ascii=False)
        headers = {
            "content-type": "application/json; charset=utf-8",
            "authorization": f"Bearer {WHAPI_TOKEN}"
        }
        
        # Koristi httpx.AsyncClient
        async with httpx.AsyncClient(timeout=WHAPI_TIMEOUT) as client:
            response = await client.post(
                    f"{WHAPI_BASE_URL}/messages/text",
                    content=payload.encode("utf-8"),
                    headers=headers
                )    
            if response.status_code < 300:
                print(f"[INFO-SEND] Poruka uspješno poslana. Status: {response.status_code}") # ⬅️ PRINT
                return True
            else:
                print(f"[ERROR-SEND] Slanje poruke neuspješno. Status: {response.status_code}, Odgovor: {response.text}") # ⬅️ PRINT
                return False
                
    except Exception as e:
        print(f"[ERROR] posalji_tekst_poruku: {e}") # ⬅️ PRINT
        return False
