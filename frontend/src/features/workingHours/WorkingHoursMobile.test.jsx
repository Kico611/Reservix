import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import WorkingHoursMobile,{applyDayRows} from './WorkingHoursMobile';
const standard=()=>Array.from({length:7},()=>[['09:00','17:00']]);
const fixture=()=>({can_manage:true,week:'2027-01-04',today:'2027-01-05',timezone:'Europe/Sarajevo',employee_id:'e1',employees:[{id:'e1',name:'Marko'}],standard:standard(),manual_publication:false,published:true});
let oldShow,oldClose;
beforeEach(()=>{
  oldShow=Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype,'showModal');oldClose=Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype,'close');
  Object.defineProperty(HTMLDialogElement.prototype,'showModal',{configurable:true,value:function(){this.setAttribute('open','');}});
  Object.defineProperty(HTMLDialogElement.prototype,'close',{configurable:true,value:function(){this.removeAttribute('open');}});
});
afterEach(()=>{cleanup();for(const [key,desc] of [['showModal',oldShow],['close',oldClose]]){if(desc)Object.defineProperty(HTMLDialogElement.prototype,key,desc);else delete HTMLDialogElement.prototype[key];}});
function show(overrides={}){
  const props={data:fixture(),rows:Array(7).fill(null),mode:'week',day:'',busy:false,editable:true,dirty:false,onMode:vi.fn(),onNavigate:vi.fn(),onEmployee:vi.fn(),onApply:vi.fn(),onSave:vi.fn(),onDiscard:vi.fn(),onReset:vi.fn(),onPublication:vi.fn(),onRefresh:vi.fn(()=>true),...overrides};
  render(<WorkingHoursMobile {...props}/>);return props;
}
describe('mobile working hours',()=>{
  it('hides single employee selection and disallows past day edits',()=>{
    show();expect(screen.queryByRole('combobox')).toBeNull();expect(screen.queryByRole('button',{name:'Uredi Ponedjeljak'})).toBeNull();expect(screen.getByRole('button',{name:'Uredi Utorak'})).toBeTruthy();
  });
  it('shows selector for multiple employees',()=>{
    const data=fixture();data.employees.push({id:'e2',name:'Ana'});const p=show({data});fireEvent.change(screen.getByRole('combobox',{name:'Zaposlenik'}),{target:{value:'e2'}});expect(p.onEmployee).toHaveBeenCalledWith('e2');
  });
  it('applies local day draft and selected copy targets without saving',()=>{
    const p=show();fireEvent.click(screen.getByRole('button',{name:'Uredi Utorak'}));fireEvent.change(screen.getByLabelText('Smjena 1 od'),{target:{value:'10:00'}});fireEvent.click(screen.getByRole('button',{name:'Kopiraj smjene na druge dane'}));expect(screen.getByRole('checkbox',{name:'Ponedjeljak'}).disabled).toBe(true);fireEvent.click(screen.getByRole('checkbox',{name:'Srijeda'}));fireEvent.click(screen.getByRole('button',{name:'Primijeni izmjene'}));expect(p.onApply).toHaveBeenCalledWith(1,[['10:00','17:00']],[2]);expect(p.onSave).not.toHaveBeenCalled();
  });
  it('rejects invalid intervals and permits cancelling the sheet',()=>{
    const p=show();fireEvent.click(screen.getByRole('button',{name:'Uredi Utorak'}));fireEvent.change(screen.getByLabelText('Smjena 1 od'),{target:{value:'18:00'}});fireEvent.click(screen.getByRole('button',{name:'Primijeni izmjene'}));expect(screen.getByRole('alert')).toBeTruthy();expect(p.onApply).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Odustani'}));expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('passes salon-wide manual publication action and blocks it for dirty drafts',()=>{
    const data={...fixture(),manual_publication:true,published:false};const p=show({data});fireEvent.click(screen.getByRole('button',{name:'Objavi tjedan za sve'}));expect(p.onPublication).toHaveBeenCalledWith({action:'publish',week:data.week});cleanup();const dirty=show({data,dirty:true});expect(screen.getByRole('button',{name:'Objavi tjedan za sve'}).disabled).toBe(true);fireEvent.click(screen.getByRole('button',{name:'Spremi raspored'}));expect(dirty.onSave).toHaveBeenCalledTimes(1);
  });
  it('keeps employee view read-only',()=>{
    show({editable:false,canManagePublication:false});expect(screen.queryByRole('button',{name:'Uredi Utorak'})).toBeNull();expect(screen.queryByRole('button',{name:'Spremi raspored'})).toBeNull();expect(screen.queryByRole('button',{name:'Vrati tjedan na standardno'})).toBeNull();
  });
  it('copies independently, preserves past days and restores inheritance only on source',()=>{
    const data=fixture(),rows=Array(7).fill(null);const result=applyDayRows(rows,data,'week',1,[['12:00','16:00']],[0,2]);expect(result[0]).toBeNull();expect(result[2]).toEqual(result[1]);expect(result[2]).not.toBe(result[1]);expect(result[2][0]).not.toBe(result[1][0]);expect(rows[1]).toBeNull();const reset=applyDayRows(result,data,'week',1,null,[2]);expect(reset[1]).toBeNull();expect(reset[2]).toEqual(data.standard[1]);expect(applyDayRows(rows,data,'week',0,[],[])).toBe(rows);
  });
});
