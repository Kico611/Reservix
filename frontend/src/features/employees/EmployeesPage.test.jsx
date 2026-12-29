import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import EmployeesPage from './EmployeesPage';
import {employeeRequest} from './employeeApi';
vi.mock('./employeeApi',()=>({employeeRequest:vi.fn()}));
const workspace={tenant_id:'t',salon_id:'s',role:'owner'};
const row={id:'e',name:'Marko',phone_number:null,active:true,version:'v',is_self:false,account:null,account_conflict:false};
const data={employees:[row]};
const setup={id:'new',setup_token:'demo-setup-code',expires_at:'2027-01-01T12:00:00Z'};
function show(){render(<MemoryRouter><WorkspaceContext.Provider value={{workspace,user:{full_name:'Owner'},onLogout:vi.fn(),refresh:vi.fn()}}><EmployeesPage/></WorkspaceContext.Provider></MemoryRouter>);}
beforeEach(()=>{employeeRequest.mockReset();employeeRequest.mockImplementation((_w,path,opts)=>Promise.resolve(opts?.body?(opts.body.email?setup:{id:'e'}):data));});
afterEach(()=>{cleanup();vi.restoreAllMocks();});
describe('employees',()=>{
 it('uses a single add flow for all employees',async()=>{show();await screen.findByText('Marko');expect(screen.queryByRole('button',{name:'Dodaj sebe u raspored'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:/Dodaj zaposlenika/}));expect(screen.getByLabelText('Omogući pristup aplikaciji').checked).toBe(false);expect(screen.getByText(/Ako dodajete sebe/)).toBeTruthy();});
 it('creates a worker without app access by default',async()=>{show();fireEvent.click(await screen.findByRole('button',{name:/Dodaj zaposlenika/}));fireEvent.change(screen.getByLabelText('Ime i prezime'),{target:{value:'New'}});expect(screen.queryByLabelText('E-mail zaposlenika')).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Dodaj zaposlenika',exact:true}));await waitFor(()=>expect(employeeRequest).toHaveBeenCalledWith(workspace,'',{auth:false,body:{name:'New',phone_number:null}}));});
 it('creates worker and access in one request',async()=>{show();fireEvent.click(await screen.findByRole('button',{name:/Dodaj zaposlenika/}));fireEvent.change(screen.getByLabelText('Ime i prezime'),{target:{value:'New'}});fireEvent.click(screen.getByLabelText('Omogući pristup aplikaciji'));fireEvent.change(screen.getByLabelText('E-mail zaposlenika'),{target:{value:'new@example.com'}});fireEvent.click(screen.getByRole('button',{name:'Dodaj zaposlenika',exact:true}));await waitFor(()=>expect(employeeRequest).toHaveBeenCalledWith(workspace,'',{auth:false,body:{name:'New',phone_number:null,email:'new@example.com'}}));expect((await screen.findByLabelText('Jednokratni kod',{selector:'input'})).value).toBe(setup.setup_token);});
 it('can enable access later',async()=>{show();fireEvent.click(await screen.findByRole('button',{name:'Više opcija za Marko'}));fireEvent.click(screen.getByRole('button',{name:'Omogući pristup aplikaciji'}));fireEvent.change(screen.getByLabelText('E-mail zaposlenika'),{target:{value:'new@example.com'}});fireEvent.click(screen.getByRole('button',{name:'Omogući pristup',exact:true}));await waitFor(()=>expect(employeeRequest).toHaveBeenCalledWith(workspace,'accounts',{auth:true,body:{role:'employee',tenant_id:'t',salon_id:'s',employee_id:'e',email:'new@example.com',full_name:'Marko'}}));});
 it('links calendar to employee',async()=>{show();expect((await screen.findByRole('link',{name:'Raspored'})).getAttribute('href')).toBe('/calendar?employee=e');});
 it('deactivates with version',async()=>{vi.spyOn(window,'confirm').mockReturnValue(true);show();fireEvent.click(await screen.findByRole('button',{name:'Više opcija za Marko'}));fireEvent.click(screen.getByRole('button',{name:'Deaktiviraj zaposlenika'}));await waitFor(()=>expect(employeeRequest).toHaveBeenCalledWith(workspace,'e/update',{auth:false,body:{name:'Marko',phone_number:null,active:'no',version:'v'}}));});
});
