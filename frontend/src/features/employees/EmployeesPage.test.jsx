import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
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
 it('deactivates with version',async()=>{show();fireEvent.click(await screen.findByRole('button',{name:'Više opcija za Marko'}));fireEvent.click(screen.getByRole('button',{name:'Deaktiviraj zaposlenika'}));fireEvent.click(await screen.findByRole('button',{name:'Deaktiviraj',exact:true}));await waitFor(()=>expect(employeeRequest).toHaveBeenCalledWith(workspace,'e/update',{auth:false,body:{name:'Marko',phone_number:null,active:'no',version:'v'}}));});
});

it('opens employee edit in a dialog and preserves the original values',async()=>{
  show();fireEvent.click(await screen.findByRole('button',{name:'Uredi'}));
  const dialog=screen.getByRole('dialog',{name:'Obrazac zaposlenika'});
  expect(within(dialog).getByLabelText('Ime i prezime').value).toBe('Marko');
  fireEvent.click(within(dialog).getByRole('button',{name:'Zatvori'}));
  expect(screen.queryByRole('dialog')).toBeNull();
});
it('keeps a failed employee save visible inside its dialog',async()=>{
  employeeRequest.mockImplementation((_w,_path,opts)=>opts?.body?Promise.reject(Object.assign(new Error('Neispravan unos'),{status:400})):Promise.resolve(data));
  show();fireEvent.click(await screen.findByRole('button',{name:/Dodaj zaposlenika/}));
  const dialog=screen.getByRole('dialog',{name:'Obrazac zaposlenika'});
  fireEvent.change(within(dialog).getByLabelText('Ime i prezime'),{target:{value:'Test'}});
  fireEvent.click(within(dialog).getByRole('button',{name:'Dodaj zaposlenika',exact:true}));
  expect((await within(dialog).findByRole('alert')).textContent).toContain('Neispravan unos');
  expect(within(dialog).getByLabelText('Ime i prezime').value).toBe('Test');
});
it('shows the one-time code in a separate dismissible dialog',async()=>{
  show();fireEvent.click(await screen.findByRole('button',{name:/Dodaj zaposlenika/}));
  const dialog=screen.getByRole('dialog',{name:'Obrazac zaposlenika'});
  fireEvent.change(within(dialog).getByLabelText('Ime i prezime'),{target:{value:'New'}});
  fireEvent.click(within(dialog).getByLabelText('Omogući pristup aplikaciji'));
  fireEvent.change(within(dialog).getByLabelText('E-mail zaposlenika'),{target:{value:'new@example.com'}});
  fireEvent.click(within(dialog).getByRole('button',{name:'Dodaj zaposlenika',exact:true}));
  const code=await screen.findByRole('dialog',{name:'Kod za postavljanje lozinke'});
  expect(within(code).getByLabelText('Jednokratni kod',{selector:'input'}).value).toBe(setup.setup_token);
  fireEvent.click(within(code).getByRole('button',{name:'Sakrij kod'}));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByLabelText('Jednokratni kod',{selector:'input'})).toBeNull();
});
