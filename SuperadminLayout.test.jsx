import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import {MemoryRouter, Route, Routes, useLocation} from 'react-router-dom';
import AdminLayout from './AdminLayout';
import {loadWorkspaces} from '../features/workspace/workspaceApi';
import {authApi} from '../features/auth/authApi';

vi.mock('../features/workspace/workspaceApi',()=>({loadWorkspaces:vi.fn()}));
vi.mock('../features/auth/authApi',()=>({authApi:{logout:vi.fn()}}));
vi.mock('../features/dashboard/DashboardPage',()=>({default:()=> <div>Salon dashboard</div>}));
const user = {id:'test-user', email:'test@example.com', full_name:'Test User', memberships:[]};
const owner = {tenant_id:'a', tenant_name:'A', salon_id:'s1', salon_name:'Salon A',role:'owner',employee_id:null};
const employee = {...owner, role:'employee', employee_id:'e1', employee_name:'Radnik'};
function Location(){return <output data-testid="location">{useLocation().pathname}</output>;}
function show(path, directory, onLogout=vi.fn()){
  loadWorkspaces.mockResolvedValue(directory);
  render(<MemoryRouter initialEntries={[path]}><Location/><Routes><Route path="/*" element={<AdminLayout user={user} onLogout={onLogout}/>}/></Routes></MemoryRouter>);
  return onLogout;
}
const platform = {is_super_admin:true,workspaces:[]};
afterEach(cleanup);
beforeEach(()=>{vi.resetAllMocks();authApi.logout.mockResolvedValue(null);});

describe('Superadmin routing and navigation',()=>{
  it('redirects platform login to isolated dashboard and hides subscriptions',async()=>{
    show('/',platform);
    await screen.findByRole('heading',{name:'Pregled sustava',level:1});
    expect(screen.getByTestId('location').textContent).toBe('/superadmin/dashboard');
    const nav=screen.getByRole('navigation',{name:'Superadmin navigacija'});
    expect(within(nav).getByRole('link',{name:'Saloni'})).toBeTruthy();
    expect(within(nav).getByRole('link',{name:'Incidenti'})).toBeTruthy();
    expect(within(nav).queryByRole('link',{name:/pretplate|uplate/i})).toBeNull();
    expect(within(nav).queryByRole('link',{name:'Kalendar'})).toBeNull();
    expect(screen.queryByRole('combobox',{name:'Odaberi salon'})).toBeNull();
    fireEvent.click(within(nav).getByRole('link',{name:'Saloni'}));
    await screen.findByRole('heading',{name:'Saloni',level:1});
    expect(screen.getByTestId('location').textContent).toBe('/superadmin/tenants');
    expect(within(nav).getByRole('link',{name:'Saloni'}).getAttribute('aria-current')).toBe('page');
  });
  it('supports a direct superadmin route and real profile page',async()=>{
    show('/superadmin/profile',platform);
    await screen.findByRole('heading',{name:'Moj profil',level:1});
    expect(screen.getByRole('heading',{name:'Podaci računa'})).toBeTruthy();
    expect(screen.getByTestId('location').textContent).toBe('/superadmin/profile');
  });
  it('redirects legacy links into the platform namespace',async()=>{
    show('/channels',platform);
    await screen.findByRole('heading',{name:'WhatsApp kanali',level:1});
    expect(screen.getByTestId('location').textContent).toBe('/superadmin/channels');
  });
  it.each([owner,employee])('rejects platform routes for $role even if client user claims admin',async(workspace)=>{
    user.is_super_admin=true;
    try {
      show('/superadmin/channels',{is_super_admin:false,workspaces:[workspace]});
      await screen.findByRole('heading',{name:'Pregled',level:1});
      expect(screen.getByTestId('location').textContent).toBe('/dashboard');
      expect(screen.queryByRole('navigation',{name:'Superadmin navigacija'})).toBeNull();
    } finally {delete user.is_super_admin;}
  });
  it('unassigned user is redirected to profile',async()=>{
    show('/superadmin/tenants',{is_super_admin:false,workspaces:[]});
    await screen.findByRole('heading',{name:'Moj profil',level:1});
    expect(screen.getByTestId('location').textContent).toBe('/profile');
    expect(screen.queryByRole('navigation',{name:'Superadmin navigacija'})).toBeNull();
  });
  it('uses existing logout flow',async()=>{
    const onLogout=show('/superadmin',platform);
    await screen.findByRole('heading',{name:'Pregled sustava',level:1});
    fireEvent.click(screen.getByRole('button',{name:'Odjavi se'}));
    await waitFor(()=>expect(onLogout).toHaveBeenCalledTimes(1));
    expect(authApi.logout).toHaveBeenCalledTimes(1);
  });
});
