import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import AccountsPage from './AccountsPage';
const owner={id:'owner-1',email:'owner@example.com',full_name:'Test Owner',is_super_admin:false,is_active:true,password_set:true,setup_pending:false,version:'v1',memberships:[{role:'owner',tenant_id:'t1',tenant_name:'Salon A',effective:true}]};
const admin={...owner,id:'admin',email:'admin@example.com',full_name:'Platform Admin',is_super_admin:true,memberships:[]};
const data={accounts:[owner,admin],tenants:[{id:'t1',name:'Salon A'}]};
const reply=(body,status=200)=>({ok:status<400,status,json:async()=>body});
let mock;
beforeEach(()=>{mock=vi.fn().mockResolvedValue(reply(data));vi.stubGlobal('fetch',mock);});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
function show(){render(<WorkspaceContext.Provider value={{onLogout:vi.fn()}}><AccountsPage/></WorkspaceContext.Provider>);}
it('lists accounts and protects platform admin from destructive actions',async()=>{show();await screen.findByText('Platform Admin');expect(screen.getAllByRole('button',{name:'Deaktiviraj račun'})).toHaveLength(1);expect(screen.getAllByRole('button',{name:'Resetiraj lozinku'})).toHaveLength(1);fireEvent.change(screen.getByLabelText('Pretraži'),{target:{value:'owner@example.com'}});expect(screen.queryByText('Platform Admin')).toBeNull();});
it('creates owner with existing endpoint and displays one-time setup code',async()=>{mock.mockImplementation(async (url,opts)=>url==='/api/auth/accounts'?reply({setup_token:'one-time-code',expires_at:'2027-01-02T10:00:00Z'},201):reply(data));show();await screen.findByText('Test Owner');fireEvent.click(screen.getByRole('button',{name:'+ Novi vlasnik'}));const d=screen.getByRole('dialog');fireEvent.change(within(d).getByLabelText('Poslovni subjekt'),{target:{value:'t1'}});fireEvent.change(within(d).getByLabelText('E-mail'),{target:{value:'new@example.com'}});fireEvent.click(within(d).getByRole('button',{name:'Kreiraj vlasnika'}));await screen.findByDisplayValue('one-time-code');const call=mock.mock.calls.find(c=>c[0]==='/api/auth/accounts');expect(JSON.parse(call[1].body)).toEqual({email:'new@example.com',full_name:null,role:'owner',tenant_id:'t1'});fireEvent.click(within(d).getByRole('button',{name:'Zatvori'}));expect(screen.queryByDisplayValue('one-time-code')).toBeNull();});
it('requires explicit confirmation to deactivate',async()=>{show();await screen.findByText('Test Owner');fireEvent.click(screen.getByRole('button',{name:'Deaktiviraj račun'}));expect(mock.mock.calls.some(c=>c[1]?.method==='POST')).toBe(false);fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Potvrdi'}));await waitFor(()=>expect(mock.mock.calls.some(c=>c[0]==='/api/superadmin/accounts/owner-1/status'&&JSON.parse(c[1].body).status==='inactive')).toBe(true));});
