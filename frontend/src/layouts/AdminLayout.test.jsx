import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter, Route, Routes} from 'react-router-dom';
import AdminLayout from './AdminLayout';
import {loadWorkspaces} from '../features/workspace/workspaceApi';
import {authApi} from '../features/auth/authApi';
vi.mock('../features/workspace/workspaceApi',()=>({loadWorkspaces:vi.fn()}));
vi.mock('../features/auth/authApi',()=>({authApi:{logout:vi.fn()}}));
const user={id:'u1',email:'test@example.com',full_name:'Test User',is_super_admin:false,memberships:[]};
const owner={tenant_id:'a',tenant_name:'A',salon_id:'s1',salon_name:'Salon A',role:'owner',employee_id:null,employee_name:null};
const employee={tenant_id:'b',tenant_name:'B',salon_id:'s2',salon_name:'Salon B',role:'employee',employee_id:'e',employee_name:'Radnik'};
function show(path='/',onLogout=vi.fn()) {render(<MemoryRouter initialEntries={[path]}><Routes><Route path="/*" element={<AdminLayout user={user} onLogout={onLogout}/>}/></Routes></MemoryRouter>);return onLogout;}
afterEach(cleanup);
beforeEach(()=>{vi.resetAllMocks();authApi.logout.mockResolvedValue(null);});
describe('admin layout',()=>{
  it('switches scoped permissions and redirects to dashboard',async()=>{loadWorkspaces.mockResolvedValue({is_super_admin:false,workspaces:[owner,employee]});show('/employees');await screen.findByRole('heading',{name:'Zaposlenici',level:1});fireEvent.change(screen.getByRole('combobox',{name:'Odaberi salon'}),{target:{value:'b:s2:employee:e'}});await screen.findByRole('heading',{name:'Pregled',level:1});expect(screen.queryByRole('link',{name:'Zaposlenici'})).toBeNull();});
  it('blocks direct unauthorized route',async()=>{loadWorkspaces.mockResolvedValue({is_super_admin:false,workspaces:[employee]});show('/employees');await screen.findByRole('heading',{name:'Pregled',level:1});expect(screen.queryByRole('link',{name:'Zaposlenici'})).toBeNull();});
  it('superadmin platform navigation',async()=>{loadWorkspaces.mockResolvedValue({is_super_admin:true,workspaces:[]});show();await screen.findByRole('link',{name:'WhatsApp kanali'});expect(screen.queryByRole('combobox')).toBeNull();});
  it('unassigned profile only',async()=>{loadWorkspaces.mockResolvedValue({is_super_admin:false,workspaces:[]});show('/calendar');await screen.findByRole('heading',{name:'Moj profil',level:1});expect(screen.queryByRole('link',{name:'Kalendar'})).toBeNull();});
  it('expired cookie redirects via callback',async()=>{loadWorkspaces.mockRejectedValue(Object.assign(new Error('Expired'),{status:401}));const cb=show();await waitFor(()=>expect(cb).toHaveBeenCalledTimes(1));});
  it('logout calls backend before clearing session',async()=>{loadWorkspaces.mockResolvedValue({is_super_admin:true,workspaces:[]});const cb=show();await screen.findByRole('link',{name:'Monitoring'});fireEvent.click(screen.getByRole('button',{name:'Odjavi se'}));await waitFor(()=>expect(cb).toHaveBeenCalledTimes(1));expect(authApi.logout).toHaveBeenCalledTimes(1);});
});
