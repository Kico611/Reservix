import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import CalendarPage from './CalendarPage';
import {calendarRequest} from './calendarApi';
vi.mock('./calendarApi',()=>({calendarRequest:vi.fn()}));
afterEach(cleanup);
it('authorized employee sees own booking and block controls, not staff filter',async()=>{
  const workspace={role:'employee',tenant_id:'t',salon_id:'s',employee_id:'e',employee_name:'Marko'};
  calendarRequest.mockResolvedValue({today:'2027-01-04',selected_date:'2027-01-04',generated_at:'2027-01-04T09:00:00Z',timezone:'Europe/Sarajevo',can_manage:false,can_edit:true,employees:[{id:'e',name:'Marko',active:true}],days:[{date:'2027-01-04',appointments:[],shifts:[]}]});
  render(<MemoryRouter><WorkspaceContext.Provider value={{workspace,role:'employee',onLogout:vi.fn(),refresh:vi.fn()}}><CalendarPage/></WorkspaceContext.Provider></MemoryRouter>);
  expect(await screen.findByRole('button',{name:/Nova rezervacija/})).toBeTruthy();
  expect(screen.getByRole('button',{name:'Blokiraj vrijeme'})).toBeTruthy();
  expect(screen.queryByRole('combobox',{name:'Zaposlenik'})).toBeNull();
});
