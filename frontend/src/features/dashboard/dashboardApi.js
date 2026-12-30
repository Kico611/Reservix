import {AuthError} from '../auth/authApi';

export async function loadDashboard(workspace, signal) {
  const params = new URLSearchParams({tenant_id: workspace.tenant_id, salon_id: workspace.salon_id});
  if (workspace.role === 'employee') params.set('employee_id', workspace.employee_id);
  let response;
  try {
    response = await fetch(`/api/admin/dashboard?${params}`, {signal, credentials:'include', cache:'no-store', redirect:'error', headers:{Accept:'application/json'}});
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    throw new AuthError(0, 'Nije moguće povezati se sa sustavom.');
  }
  if (!response.ok) throw new AuthError(response.status, response.status === 401 ? 'Sesija je istekla.' : response.status === 403 ? 'Pristup salonu više nije dostupan. Osvježite pristup.' : 'Nije moguće učitati pregled.');
  try {
    const data = await response.json();
    const validCount = value => Number.isSafeInteger(value) && value >= 0;
    if (!data || !/^\d{4}-\d{2}-\d{2}$/.test(data.date) || typeof data.timezone !== 'string' || !Number.isFinite(Date.parse(data.generated_at)) ||
        !['confirmed','completed','cancelled','no_show'].every(k=>validCount(data.counts?.[k])) ||
        !['capacity_minutes','occupied_minutes','remaining_free_minutes','active_employees','remaining_appointments'].every(k=>validCount(data[k])) ||
        !(data.occupancy_percent === null || (Number.isFinite(data.occupancy_percent) && data.occupancy_percent >= 0 && data.occupancy_percent <= 100)) ||
        !(workspace.role === 'employee' ? data.booking_values === null && data.unpriced_count === null : Array.isArray(data.booking_values) && data.booking_values.every(v=>/^[A-Z]{3}$/.test(v.currency) && typeof v.amount === 'string' && /^\d+(\.\d+)?$/.test(v.amount)) && validCount(data.unpriced_count)) ||
        !Array.isArray(data.upcoming) || !data.upcoming.every(a=>typeof a.id === 'string' && typeof a.employee_name === 'string' && typeof a.service_name === 'string' && (a.customer_name === null || typeof a.customer_name === 'string') && Number.isFinite(Date.parse(a.starts_at)) && Number.isFinite(Date.parse(a.ends_at)) && ['admin','whatsapp','import'].includes(a.source))) throw Error();
    new Intl.DateTimeFormat('hr-HR',{timeZone:data.timezone});
    return data;
  } catch { throw new AuthError(0,'Sustav je vratio neočekivani odgovor.'); }
}
