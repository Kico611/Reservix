export function shiftDate(date, days) {
  const d = new Date(`${date}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate()+days);
  return d.toISOString().slice(0,10);
}
export const timeLabel=(iso, zone)=>new Intl.DateTimeFormat('hr-HR',{timeZone:zone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(iso));
export const dateLabel=date=>new Intl.DateTimeFormat('hr-HR',{timeZone:'UTC',weekday:'short',day:'numeric',month:'numeric'}).format(new Date(`${date}T12:00:00Z`));
export const statusLabel={confirmed:'Potvrđena',completed:'Završena',cancelled:'Otkazana',no_show:'Nedolazak'};
export const sourceLabel={whatsapp:'WhatsApp',admin:'Ručno',import:'Uvezeno'};
export function allowedActions(appointment, now, manage) {
  if(!manage || appointment.status!=='confirmed') return [];
  if(Date.parse(appointment.starts_at)>Date.parse(now)) return ['cancelled'];
  if(Date.parse(appointment.ends_at)<=Date.parse(now)) return ['completed','no_show'];
  return [];
}
