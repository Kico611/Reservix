// UI-only views; server accepts only day/week.
export function calendarView(value) {
  return ['day','week','list'].includes(value) ? value : 'day';
}
export function apiCalendarView(view) {
  return calendarView(view)==='day' ? 'day' : 'week';
}
const normalized = value => String(value ?? '').normalize('NFD').replace(/\p{M}/gu,'').toLocaleLowerCase('hr-HR').replace(/đ/g,'d');
export function listAppointments(days, {employee='', filter='all', search=''}={}) {
  const tokens=normalized(search).trim().split(/\s+/).filter(Boolean);
  const unique=new Map();
  for(const day of days) for(const a of day.appointments) {
    if(employee && a.employee_id!==employee) continue;
    if(filter!=='all' && a.status!==filter) continue;
    const haystack=normalized([a.customer_name,a.service_name,a.employee_name].join(' '));
    if(!tokens.every(token=>haystack.includes(token))) continue;
    unique.set(a.id,a);
  }
  return [...unique.values()].sort((a,b)=>Date.parse(a.starts_at)-Date.parse(b.starts_at)||a.id.localeCompare(b.id));
}
