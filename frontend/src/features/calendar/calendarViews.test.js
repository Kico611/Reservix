import {describe,it,expect} from 'vitest';
import {calendarView,apiCalendarView,listAppointments} from './calendarViews';
const a={id:'a',starts_at:'2026-12-28T09:00:00Z',employee_id:'e1',employee_name:'Marko',customer_name:'Đuro Čović',service_name:'Šišanje',status:'confirmed'};
const b={...a,id:'b',starts_at:'2026-12-28T08:00:00Z',employee_id:'e2',employee_name:'Ivan',customer_name:'Ana',status:'cancelled'};
const days=[{appointments:[a,b]},{appointments:[a]}];
describe('unified calendar views',()=>{
  it('uses only supported API views',()=>{expect(calendarView('list')).toBe('list');expect(apiCalendarView('list')).toBe('week');expect(apiCalendarView('week')).toBe('week');expect(apiCalendarView('day')).toBe('day');expect(calendarView('invalid')).toBe('day');});
  it('deduplicates cross-day reservations and sorts chronologically',()=>expect(listAppointments(days).map(x=>x.id)).toEqual(['b','a']));
  it('searches accent-insensitively across customer, service and employee',()=>expect(listAppointments(days,{search:'DURO sisanje marko'})).toEqual([a]));
  it('combines employee and status filters',()=>{expect(listAppointments(days,{employee:'e1',filter:'cancelled'})).toEqual([]);expect(listAppointments(days,{employee:'e2',filter:'cancelled'})).toEqual([b]);});
  it('returns empty results without mutating input',()=>{expect(listAppointments(days,{search:'missing'})).toEqual([]);expect(days[0].appointments).toEqual([a,b]);});
});
