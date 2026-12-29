import {it,expect} from 'vitest';
import {shiftDate,effective,validateRows} from './workingHoursDates';
it('handles year boundary',()=>expect(shiftDate('2026-12-28',7)).toBe('2027-01-04'));
it('distinguishes closed from inherited',()=>expect(effective([[['09:00','17:00']],[['09:00','17:00']]], [null,[]])).toEqual([[['09:00','17:00']],[]]));
it('validates split shifts',()=>{expect(validateRows([[['08:00','12:00'],['13:00','17:00']]])).toBe(true);expect(validateRows([[['08:00','12:00'],['11:00','17:00']]])).toBe(false);});
