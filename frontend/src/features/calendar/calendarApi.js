import {AuthError} from '../auth/authApi';

export async function calendarRequest(workspace, path, params={}, {signal, body}={}) {
  const query = new URLSearchParams({tenant_id:workspace.tenant_id,salon_id:workspace.salon_id});
  if (workspace.role === 'employee') query.set('employee_id',workspace.employee_id);
  for (const [key,value] of Object.entries(params)) if (value) query.set(key,value);
  let response;
  try {
    response=await fetch(`/api/admin/${path}?${query}`,{method:body===undefined?'GET':'POST',signal,credentials:'include',cache:'no-store',redirect:'error',headers:{Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)})});
  } catch (err) {
    if(err.name==='AbortError') throw err;
    throw new AuthError(0,'Veza nije dostupna. Provjerite stanje prije ponavljanja akcije.');
  }
  if(!response.ok) throw new AuthError(response.status,({400:'Provjerite unesene podatke.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',404:'Rezervacija više nije dostupna.',409:'Termin ili stanje rezervacije se promijenilo. Osvježite raspored.'})[response.status]||'Zahtjev nije uspio.');
  return response.json();
}
