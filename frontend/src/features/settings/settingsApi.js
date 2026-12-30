import {AuthError} from '../auth/authApi';
export async function settingsRequest(workspace,{body,signal}={}){
  const scope=new URLSearchParams({tenant_id:workspace.tenant_id,salon_id:workspace.salon_id});
  let r;try{r=await fetch(`/api/admin/settings?${scope}`,{method:body?'POST':'GET',credentials:'include',cache:'no-store',redirect:'error',signal,headers:{Accept:'application/json',...(body?{'Content-Type':'application/json'}:{})},...(body?{body:JSON.stringify(body)}:{})});}catch(e){if(e.name==='AbortError')throw e;throw new AuthError(0,'Veza nije dostupna.');}
  if(!r.ok)throw new AuthError(r.status,({400:'Provjerite podatke.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',409:'Postavke su izmijenjene ili promjena valute nije moguća dok postoje cijene ili potvrđeni termini koji još nisu završili. Ponovno učitajte podatke.'})[r.status]||'Zahtjev nije uspio.');
  return r.json();
}
