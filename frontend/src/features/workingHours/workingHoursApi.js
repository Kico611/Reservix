import {AuthError} from '../auth/authApi';
export async function hoursRequest(workspace,{employeeId,day,body,signal,publication=false}={}) {
  const query=new URLSearchParams({tenant_id:workspace.tenant_id,salon_id:workspace.salon_id});
  if(body===undefined){if(employeeId)query.set('employee_id',employeeId);if(day)query.set('day',day);}
  const path=body===undefined?'':publication?'/publication':`/${encodeURIComponent(employeeId)}`;
  let response;
  try {response=await fetch(`/api/admin/working-hours${path}?${query}`,{method:body===undefined?'GET':'POST',credentials:'include',cache:'no-store',redirect:'error',signal,headers:{Accept:'application/json',...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)})});}
  catch(e){if(e.name==='AbortError')throw e;throw new AuthError(0,'Veza nije dostupna. Prije ponovnog spremanja provjerite raspored.');}
  if(!response.ok){const e=new AuthError(response.status,({400:'Provjerite vremena i datume.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',409:'Raspored nije spremljen. Provjerite postojeće termine ili osvježite izmijenjeni raspored.'})[response.status]||'Zahtjev nije uspio.');if(response.status===409){try{const data=await response.json();e.conflicts=Array.isArray(data.conflicts)?data.conflicts:[];}catch{e.conflicts=[];}}throw e;}
  return response.json();
}
