import {afterEach, beforeEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen,fireEvent} from '@testing-library/react';
import WorkingHoursMobile from './WorkingHoursMobile';
let oldShow, oldClose;
beforeEach(() => {
  oldShow = Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype, 'showModal');
  oldClose = Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype, 'close');
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true,
    value: function () { this.setAttribute('open', ''); },
  });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', {
    configurable: true,
    value: function () { this.removeAttribute('open'); },
  });
});
afterEach(() => {
  cleanup();
  for (const [key, descriptor] of [['showModal', oldShow], ['close', oldClose]]) {
    if (descriptor) Object.defineProperty(HTMLDialogElement.prototype, key, descriptor);
    else delete HTMLDialogElement.prototype[key];
  }
});
it('employee can edit own hours but cannot publish or change publication mode',()=>{
  const onPublication=vi.fn();
  const data={week:'2027-01-04',today:'2027-01-04',timezone:'Europe/Sarajevo',employee_id:'e',employees:[{id:'e',name:'Marko'}],standard:Array.from({length:7},()=>[['09:00','17:00']]),manual_publication:true,published:false,can_manage:false,can_edit:true};
  render(<WorkingHoursMobile data={data} rows={Array(7).fill(null)} mode="week" day="" busy={false} editable dirty={false} canManagePublication={false} onMode={vi.fn()} onNavigate={vi.fn()} onEmployee={vi.fn()} onApply={vi.fn()} onSave={vi.fn()} onDiscard={vi.fn()} onReset={vi.fn()} onPublication={onPublication} onRefresh={vi.fn()}/>);
  expect(screen.getByRole('button',{name:'Uredi Ponedjeljak'})).toBeTruthy();
  expect(screen.queryByRole('button',{name:/Objavi tjedan/})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Postavke rasporeda'}));
  expect(screen.getByRole('dialog')).toBeTruthy();
  expect(screen.queryByRole('radio', {name: /Automatska objava/})).toBeNull();
  expect(screen.queryByRole('radio',{name:/Ručna objava/})).toBeNull();
  expect(screen.queryByRole('button', {name: 'Spremi postavke'})).toBeNull();
  expect(onPublication).not.toHaveBeenCalled();
});
