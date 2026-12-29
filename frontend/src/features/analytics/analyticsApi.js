import {AuthError} from '../auth/authApi';
export async function analyticsRequest(workspace,query,signal){
  const params=new URLSearchParams({...query,tenant_id:workspace.tenant_id,salon_id:workspace.salon_id});
  let response;
  try{response=await fetch(`/api/admin/analytics?${params}`,{credentials:'include',cache:'no-store',redirect:'error',signal,headers:{Accept:'application/json'}});}
  catch(e){if(e.name==='AbortError')throw e;throw new AuthError(0,'Veza nije dostupna. Pokušajte ponovno.');}
  if(!response.ok)throw new AuthError(response.status,({400:'Odaberite ispravno razdoblje (najviše 366 dana).',401:'Sesija je istekla.',403:'Pristup nije dopušten.',422:'Provjerite datume.'})[response.status]||'Statistika nije dostupna.');
  return response.json();
}
