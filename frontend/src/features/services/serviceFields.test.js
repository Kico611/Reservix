import {describe,it,expect} from 'vitest';
import {priceInput,durationInput,serviceForm,servicePayload} from './serviceFields';
describe('service fields',()=>{
  it('accepts local decimal comma and zero',()=>{expect(priceInput('12,50')).toBe('12.50');expect(priceInput('0')).toBe('0');expect(priceInput('')).toBeNull();});
  it('rejects invalid prices',()=>{for(const x of ['-1','1.234','1e3','100000000','NaN'])expect(()=>priceInput(x)).toThrow();});
  it('validates duration',()=>{expect(durationInput('30')).toBe(30);expect(durationInput('',true)).toBeNull();for(const x of ['0','2.5','1441',''])expect(()=>durationInput(x)).toThrow();});
  it('preserves version and custom values',()=>{const row={id:'s',version:'v',name:'Šišanje',description:null,price:'20.00',duration_minutes:30,active:true,assignments:[{employee_id:'e',custom_duration_minutes:null,custom_price:'0.00'}]};expect(servicePayload(serviceForm(row))).toEqual({version:'v',name:'Šišanje',description:null,price:'20.00',duration_minutes:30,active:true,assignments:row.assignments});});
  it('creates without version',()=>{const f=serviceForm(null);f.name='Nova';expect(servicePayload(f)).not.toHaveProperty('version');});
});
