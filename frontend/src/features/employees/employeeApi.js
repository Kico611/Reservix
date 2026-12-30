import {AuthError} from '../auth/authApi';
const errors={400:'Provjerite unesene podatke.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',409:'Promjena nije moguća. E-mail je možda već u uporabi, zaposlenik ima potvrđene termine, već je izbrisan ili su podaci izmijenjeni. Provjerite popis prije ponavljanja.'};
export async function employeeRequest(workspace,path='',{body,signal,auth=false}={}){
  const scope=new URLSearchParams({tenant_id:workspace.tenant_id,salon_id:workspace.salon_id});
  const url=auth?`/api/auth/${path}`:`/api/admin/employees${path?'/'+path:''}?${scope}`;
  let response;
  try{response=await fetch(url,{method:body===undefined?'GET':'POST',signal,credentials:'include',cache:'no-store',redirect:'error',headers:{Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)})});}
  catch(e){if(e.name==='AbortError')throw e;throw new AuthError(0,'Veza nije dostupna. Provjerite stanje prije ponavljanja zahtjeva.');}
  if(!response.ok)throw new AuthError(response.status,errors[response.status]||'Zahtjev nije uspio.');
  return response.json();
}
