import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import {calendarRequest} from './calendarApi';
import CalendarPage from './CalendarPage';
vi.mock('./calendarApi',()=>({calendarRequest:vi.fn()}));
const workspace={tenant_id:'t',salon_id:'s',role:'owner'};
const appointment={id:'a',employee_id:'e',employee_name:'Marko',customer_name:'Petar',service_name:'Šišanje',starts_at:'2026-12-28T10:00:00Z',ends_at:'2026-12-28T10:30:00Z',status:'confirmed',source:'admin',price:'20',currency:'BAM',notes:null};
const day={date:'2026-12-28',appointments:[appointment],shifts:[]};
const response={today:day.date,selected_date:day.date,generated_at:'2026-12-28T09:00:00Z',timezone:'Europe/Sarajevo',can_manage:true,employees:[{id:'e',name:'Marko',active:true}],days:[day]};
function show(path='/calendar',role='owner'){
  render(<MemoryRouter initialEntries={[path]}><WorkspaceContext.Provider value={{workspace:{...workspace,role,employee_id:role==='employee'?'e':null},role,onLogout:vi.fn(),refresh:vi.fn()}}><CalendarPage/></WorkspaceContext.Provider></MemoryRouter>);
}
beforeEach(()=>{calendarRequest.mockReset();calendarRequest.mockResolvedValue(response);});
afterEach(cleanup);
describe('unified calendar UI',()=>{
  it('changes to weekly list and opens the same reservation detail',async()=>{show();fireEvent.click(await screen.findByRole('button',{name:'Popis'}));await screen.findByRole('region',{name:'Popis rezervacija'});await waitFor(()=>expect(calendarRequest.mock.calls.at(-1)[2].view).toBe('week'));fireEvent.click(screen.getByRole('button',{name:/Petar/}));expect(screen.getByRole('region',{name:'Detalji rezervacije'})).toBeTruthy();expect(screen.getByRole('dialog',{name:'Detalji i uređivanje rezervacije'})).toBeTruthy();expect(within(screen.getByRole('dialog')).getByText('Klijent',{exact:true})).toBeTruthy();expect(within(screen.getByRole('dialog')).getByText('Trajanje',{exact:true})).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Zatvori'}));expect(screen.queryByRole('dialog')).toBeNull();});
  it('filters list by name and preserves employee read-only UI',async()=>{show('/calendar?view=list','employee');await screen.findByRole('region',{name:'Popis rezervacija'});expect(screen.queryByRole('button',{name:/Nova rezervacija/})).toBeNull();fireEvent.change(screen.getByRole('searchbox',{name:'Pretraži rezervacije'}),{target:{value:'No match'}});expect(screen.getByText('Nema rezervacija za odabrane filtre.')).toBeTruthy();});
});

describe('creation dialogs',()=>{
  it('opens and closes reservation and block dialogs',async()=>{
    calendarRequest.mockImplementation((_w,path)=>Promise.resolve(path==='calendar/catalog'?[]:response));
    show();fireEvent.click(await screen.findByRole('button',{name:/Nova rezervacija/}));
    let dialog=await screen.findByRole('dialog',{name:'Nova rezervacija'});
    fireEvent.click(within(dialog).getByRole('button',{name:'Zatvori'}));
    expect(screen.queryByRole('dialog')).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Blokiraj vrijeme'}));
    dialog=await screen.findByRole('dialog',{name:'Blokiraj vrijeme'});
    fireEvent.click(within(dialog).getByRole('button',{name:'Zatvori'}));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
