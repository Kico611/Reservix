import {describe,it,expect} from 'vitest';
import {shiftDate,timeLabel,allowedActions} from './calendarDates';
describe('calendar date and status rules',()=>{
  it('crosses month/year without local timezone drift',()=>{expect(shiftDate('2026-12-31',1)).toBe('2027-01-01');expect(shiftDate('2026-03-29',-1)).toBe('2026-03-28');});
  it('formats Sarajevo time',()=>expect(timeLabel('2026-12-28T11:00:00Z','Europe/Sarajevo')).toBe('12:00'));
  const booking={status:'confirmed',starts_at:'2026-12-28T10:00:00Z',ends_at:'2026-12-28T10:30:00Z'};
  it('only managers can change status',()=>expect(allowedActions(booking,'2026-12-28T09:00:00Z',false)).toEqual([]));
  it('future bookings can be cancelled',()=>expect(allowedActions(booking,'2026-12-28T09:00:00Z',true)).toEqual(['cancelled']));
  it('only ended bookings can be marked complete/no show',()=>{expect(allowedActions(booking,'2026-12-28T10:15:00Z',true)).toEqual([]);expect(allowedActions(booking,'2026-12-28T10:30:00Z',true)).toEqual(['completed','no_show']);});
  it('terminal state cannot be changed',()=>expect(allowedActions({...booking,status:'cancelled'},'2026-12-28T09:00:00Z',true)).toEqual([]));
});
