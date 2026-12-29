import {AuthError} from '../auth/authApi';
const errors={400:'Provjerite unesene podatke.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',404:'Klijent više nije dostupan u ovom salonu.',409:'Podaci su u međuvremenu izmijenjeni. Ponovno otvorite klijenta.',422:'Provjerite upit.'};
export async function customerRequest(workspace,path='',{query={},body,signal}={}){
  const params=new URLSearchParams({...query,tenant_id:workspace.tenant_id,salon_id:workspace.salon_id});
  let response;
  try{response=await fetch(`/api/admin/customers${path?'/'+path:''}?${params}`,{method:body===undefined?'GET':'POST',credentials:'include',cache:'no-store',redirect:'error',signal,headers:{Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)})});}
  catch(e){if(e.name==='AbortError')throw e;throw new AuthError(0,'Veza nije dostupna. Pokušajte ponovno.');}
  if(!response.ok)throw new AuthError(response.status,errors[response.status]||'Zahtjev nije uspio.');
  return response.json();
}
