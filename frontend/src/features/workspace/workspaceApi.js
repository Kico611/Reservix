import {AuthError} from '../auth/authApi';

export async function loadWorkspaces(signal) {
  let response;
  try {
    response = await fetch('/api/admin/workspaces', {signal, credentials:'include', cache:'no-store', redirect:'error', headers:{Accept:'application/json'}});
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    throw new AuthError(0, 'Nije moguće dohvatiti salone. Provjerite vezu.');
  }
  if (!response.ok) throw new AuthError(response.status, response.status === 401 ? 'Sesija je istekla.' : 'Nije moguće dohvatiti pristup salonima.');
  try {
    const data = await response.json();
    if (typeof data.is_super_admin !== 'boolean' || !Array.isArray(data.workspaces)
      || (data.is_super_admin && data.workspaces.length !== 0)
      || !data.workspaces.every(w => w && ['owner','employee'].includes(w.role)
        && ['tenant_id','tenant_name','salon_id','salon_name'].every(k => typeof w[k] === 'string' && w[k].length > 0)
        && (w.role === 'owner' ? w.employee_id === null && w.employee_name === null : typeof w.employee_id === 'string' && typeof w.employee_name === 'string'))) throw Error();
    return data;
  } catch { throw new AuthError(0,'Sustav je vratio neočekivani odgovor.'); }
}
