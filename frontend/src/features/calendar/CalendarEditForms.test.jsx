import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {AppointmentEdit,BlockForm,localDay} from './CalendarEditForms';
import {calendarRequest} from './calendarApi';
vi.mock('./calendarApi',()=>({calendarRequest:vi.fn()}));
const workspace={tenant_id:'t',salon_id:'s',role:'owner'};
const appointment={id:'a',employee_id:'e',service_id:'s1',service_name:'Šišanje',customer_name:'Demo',version:'2026-12-28T08:00:00Z',starts_at:'2026-12-28T10:00:00Z',notes:'Original'};
const callbacks=()=>({onError:vi.fn(),onClose:vi.fn(),onSaved:vi.fn()});
beforeEach(() => {
    calendarRequest.mockReset();
});;afterEach(()=>{cleanup();vi.restoreAllMocks();});
describe('Calendar 3B forms',()=>{
  it('uses salon local date',()=>expect(localDay('2026-12-28T23:30:00Z','Europe/Sarajevo')).toBe('2026-12-29'));
  it('sends note and original version',async()=>{
    calendarRequest.mockResolvedValue({id:'a'});const cb=callbacks();
    render(<AppointmentEdit appointment={appointment} mode="notes" workspace={workspace} zone="Europe/Sarajevo" {...cb}/>);
    fireEvent.change(screen.getByLabelText('Napomena'),{target:{value:'Edited'}});fireEvent.click(screen.getByRole('button',{name:'Spremi napomenu'}));
    await waitFor(()=>expect(cb.onSaved).toHaveBeenCalledTimes(1));expect(calendarRequest).toHaveBeenCalledWith(workspace,'appointments/a/notes',{}, {body:{version:appointment.version,notes:'Edited'}});
  });
  it('submits a selected move offer and its original version',async()=>{
    const slot={starts_at:'2026-12-28T11:00:00Z',ends_at:'2026-12-28T11:30:00Z',price:'20',currency:'BAM'};
    calendarRequest.mockImplementation((_w,path)=>Promise.resolve(path.endsWith('catalog')?[{id:'s1',name:'Šišanje',employees:[{id:'e',name:'Marko'}]}]:path.endsWith('slots')?[slot]:{id:'a',reminder_recorded:true}));
    const cb=callbacks();
    render(<AppointmentEdit appointment={appointment} mode="move" workspace={workspace} zone="Europe/Sarajevo" {...cb}/>);
    await screen.findByRole('option',{name:/12:00/});fireEvent.change(screen.getByLabelText('Novi termin'),{target:{value:slot.starts_at}});fireEvent.click(screen.getByRole('button',{name:'Potvrdi promjenu'}));fireEvent.click(await screen.findByRole('button',{name:'Premjesti',exact:true}));
    await waitFor(()=>expect(cb.onSaved).toHaveBeenCalledTimes(1));expect(calendarRequest).toHaveBeenLastCalledWith(workspace,'appointments/a/move',{}, {body:{version:appointment.version,employee_id:'e',service_id:'s1',...slot}});
  });
  it('submits local block fields',async()=>{
    calendarRequest.mockResolvedValue({id:'b'});const cb=callbacks();
    render(<BlockForm workspace={workspace} employees={[{id:'e',name:'Marko',active:true}]} initialEmployee="e" initialDay="2026-12-28" {...cb}/>);
    fireEvent.click(screen.getByRole('button',{name:'Blokiraj termin'}));await waitFor(()=>expect(cb.onSaved).toHaveBeenCalledTimes(1));expect(calendarRequest).toHaveBeenCalledWith(workspace,'calendar/blocks',{}, {body:{employee_id:'e',block_type:'break',start_date:'2026-12-28',start_time:'12:00',end_date:'2026-12-28',end_time:'13:00',reason:''}});
  });
});

describe('whole-day absence UI',()=>{
  for(const blockType of ['vacation','sick_leave']){
    it(`uses inclusive dates without time inputs for ${blockType}`,async()=>{
      calendarRequest.mockResolvedValue({id:'b'});const cb=callbacks();
      render(<BlockForm workspace={workspace} employees={[{id:'e',name:'Marko',active:true}]} initialEmployee="e" initialDay="2026-12-30" {...cb}/>);
      fireEvent.change(screen.getByLabelText('Vrsta blokade'),{target:{value:blockType}});
      expect(screen.queryByLabelText('Početak',{exact:true})).toBeNull();
      expect(screen.queryByLabelText('Kraj',{exact:true})).toBeNull();
      fireEvent.change(screen.getByLabelText('Posljednji dan (uključen)'),{target:{value:'2026-12-31'}});
      fireEvent.click(screen.getByRole('button',{name:'Blokiraj termin'}));
      await waitFor(()=>expect(cb.onSaved).toHaveBeenCalledTimes(1));
      expect(calendarRequest).toHaveBeenCalledWith(workspace,'calendar/blocks',{}, {body:{employee_id:'e',block_type:blockType,start_date:'2026-12-30',start_time:'00:00',end_date:'2027-01-01',end_time:'00:00',reason:''}});
    });
  }
  it('restores time fields for private blocks',()=>{
    render(<BlockForm workspace={workspace} employees={[{id:'e',name:'Marko',active:true}]} initialEmployee="e" initialDay="2026-12-30" {...callbacks()}/>);
    fireEvent.change(screen.getByLabelText('Vrsta blokade'),{target:{value:'vacation'}});
    fireEvent.change(screen.getByLabelText('Vrsta blokade'),{target:{value:'personal'}});
    expect(screen.getByLabelText('Početak',{exact:true}).value).toBe('12:00');
    expect(screen.getByLabelText('Kraj',{exact:true}).value).toBe('13:00');
  });
});
