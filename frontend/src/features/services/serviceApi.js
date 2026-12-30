import {AuthError} from '../auth/authApi';
const errors={400:'Provjerite naziv, cijenu, trajanje i odabrane zaposlenike.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',409:'Promjena nije moguća. Usluga je izmijenjena, povezana sa zaposlenikom ili potvrđenim terminom, naziv već postoji ili se valuta promijenila. Osvježite popis.'};
export async function serviceRequest(workspace,path='',{body,signal}={}){
  const scope=new URLSearchParams({tenant_id:workspace.tenant_id,salon_id:workspace.salon_id});
  let response;
  try{response=await fetch(`/api/admin/services${path?'/'+path:''}?${scope}`,{method:body===undefined?'GET':'POST',signal,credentials:'include',cache:'no-store',redirect:'error',headers:{Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)})});}
  catch(e){if(e.name==='AbortError')throw e;throw new AuthError(0,'Veza nije dostupna. Provjerite stanje prije ponavljanja.');}
  if(!response.ok)throw new AuthError(response.status,errors[response.status]||'Zahtjev nije uspio.');
  return response.json();
}
