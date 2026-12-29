import {afterEach,beforeEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,waitFor} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import CustomersPage from './CustomersPage';
import {customerRequest} from './customerApi';
vi.mock('./customerApi',()=>({customerRequest:vi.fn()}));
const workspace={tenant_id:'t',salon_id:'s'};
const customer={id:'c',name:'Marko Marić',phone_number:'+38761123456',version:'v1',total:2,completed:1,upcoming:1,cancelled:0,no_show:0,last_visit:null,next_visit:null};
const list={customers:[customer],timezone:'Europe/Sarajevo',page:1,has_more:false};
const detail={customer,timezone:'Europe/Sarajevo',page:1,has_more:false,appointments:[{id:'a',starts_at:'2027-01-01T10:00:00Z',employee_name:'Ivan',service_name:'Šišanje',source:'admin',price:'20.00',currency:'BAM',status:'completed'}]};
beforeEach(()=>{customerRequest.mockReset();customerRequest.mockImplementation((_w,path)=>Promise.resolve(path==='c'?detail:path==='c/rename'?{id:'c'}:list));});
afterEach(cleanup);
function show(){render(<WorkspaceContext.Provider value={{workspace,onLogout:vi.fn(),refresh:vi.fn()}}><CustomersPage/></WorkspaceContext.Provider>);}
it('searches the server and opens customer history',async()=>{
  show();await screen.findByText('Marko Marić');fireEvent.change(screen.getByLabelText('Pretraži klijente'),{target:{value:'Marko'}});fireEvent.click(screen.getByRole('button',{name:'Pretraži'}));
  await waitFor(()=>expect(customerRequest).toHaveBeenCalledWith(workspace,'',expect.objectContaining({query:{q:'Marko',page:1}})));
  fireEvent.click(await screen.findByRole('button',{name:/Marko Marić/}));await screen.findByText('Šišanje');expect(screen.getByText('Završena')).toBeTruthy();
});
it('renames with the current version without changing phone',async()=>{
  show();fireEvent.click(await screen.findByRole('button',{name:/Marko Marić/}));fireEvent.click(await screen.findByRole('button',{name:'Uredi ime'}));
  fireEvent.change(screen.getByLabelText('Ime i prezime'),{target:{value:'Marko Novi'}});fireEvent.click(screen.getByRole('button',{name:'Spremi ime'}));
  await waitFor(()=>expect(customerRequest).toHaveBeenCalledWith(workspace,'c/rename',{body:{name:'Marko Novi',version:'v1'}}));
});
