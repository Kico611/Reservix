import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import EmployeesPage from './EmployeesPage';
import {employeeRequest} from './employeeApi';
vi.mock('./employeeApi',()=>({employeeRequest:vi.fn()}));
const workspace={tenant_id:'t',salon_id:'s',role:'owner'};
const row={id:'e',name:'Marko',phone_number:null,active:false,version:'v',is_self:false,account:null,account_conflict:false};
function show(){render(<MemoryRouter><WorkspaceContext.Provider value={{workspace,user:{full_name:'Owner'},onLogout:vi.fn(),refresh:vi.fn()}}><EmployeesPage/></WorkspaceContext.Provider></MemoryRouter>);}
beforeEach(()=>{employeeRequest.mockReset();let archived=false;employeeRequest.mockImplementation((_w,path,opts)=>{if(path==='e/archive'&&opts?.body){archived=true;return Promise.resolve({id:'e'});}return Promise.resolve({employees:archived?[]:[row]});});});
afterEach(cleanup);
async function open(){show();fireEvent.click(await screen.findByRole('button',{name:'Više opcija za Marko'}));fireEvent.click(screen.getByRole('button',{name:'Izbriši zaposlenika'}));}
it('archives only after custom confirmation and refreshes list',async()=>{await open();fireEvent.click(await screen.findByRole('button',{name:'Izbriši',exact:true}));await waitFor(()=>expect(employeeRequest).toHaveBeenCalledWith(workspace,'e/archive',{auth:false,body:{version:'v'}}));await waitFor(()=>expect(screen.queryByText('Marko')).toBeNull());});
it('cancel does not archive',async()=>{await open();fireEvent.click(await screen.findByRole('button',{name:'Odustani',exact:true}));await waitFor(()=>expect(screen.queryByRole('button',{name:'Izbriši',exact:true})).toBeNull());expect(employeeRequest.mock.calls.some(c=>c[1]==='e/archive')).toBe(false);expect(screen.getByText('Marko')).toBeTruthy();});
