import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {MemoryRouter,useLocation} from 'react-router-dom';
import {navigationFor} from '../features/workspace/workspacePolicy';
import MobileNavigation from './MobileNavigation';
import SuperadminLayout from './SuperadminLayout';

vi.mock('../features/superadmin/SalonsPage',()=>({default:()=> <div>Saloni test</div>}));
vi.mock('../features/superadmin/ChannelsPage',()=>({default:()=> <div>Kanali test</div>}));
vi.mock('../features/superadmin/AccountsPage',()=>({default:()=> <div>Računi test</div>}));
vi.mock('../features/settings/ProfilePage',()=>({default:()=> <div>Profil test</div>}));
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
function Location(){return <output aria-label="Mobilna ruta">{useLocation().pathname}</output>;}
function show(path='/superadmin/channels'){
  const logout=vi.fn();
  render(<MemoryRouter initialEntries={[path]}><MobileNavigation menu={navigationFor('superadmin')} role="superadmin" busy={false} onLogout={logout}/><Location/></MemoryRouter>);
  return logout;
}
describe('Superadmin mobile navigation',()=>{
  it('uses only platform paths for the four primary tabs',()=>{
    show();const nav=screen.getByRole('navigation',{name:'Mobilna Superadmin navigacija'});
    const links=within(nav).getAllByRole('link');
    expect(links.map(link=>link.getAttribute('href'))).toEqual(['/superadmin/dashboard','/superadmin/tenants','/superadmin/accounts','/superadmin/channels']);
    expect(within(nav).getByRole('link',{name:'WhatsApp kanali'}).getAttribute('aria-current')).toBe('page');
    fireEvent.click(within(nav).getByRole('link',{name:'Saloni'}));
    expect(screen.getByLabelText('Mobilna ruta').textContent).toBe('/superadmin/tenants');
  });
  it('shows remaining modules and closes after navigation',()=>{
    show();fireEvent.click(screen.getByRole('button',{name:'Više'}));
    const sheet=screen.getByRole('dialog',{name:'Više'});
    for(const name of ['Monitoring','Outbox','Incidenti','Održavanje','Audit log','Moj profil']) expect(within(sheet).getByRole('link',{name})).toBeTruthy();
    expect(within(sheet).queryByRole('link',{name:'Kalendar'})).toBeNull();
    fireEvent.click(within(sheet).getByRole('link',{name:'Outbox'}));
    expect(screen.getByLabelText('Mobilna ruta').textContent).toBe('/superadmin/outbox');
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('delegates logout to the existing callback',()=>{
    const logout=show();fireEvent.click(screen.getByRole('button',{name:'Više'}));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Odjavi se'}));
    expect(logout).toHaveBeenCalledTimes(1);expect(screen.queryByRole('dialog')).toBeNull();
  });
  it.each([true,false])('renders the correct navigation for mobile=%s',(mobile)=>{
    vi.stubGlobal('matchMedia',vi.fn(()=>({matches:mobile,addEventListener:vi.fn(),removeEventListener:vi.fn()})));
    render(<MemoryRouter initialEntries={['/superadmin/dashboard']}><SuperadminLayout user={{email:'test@example.com'}} refresh={vi.fn()} onLogout={vi.fn()} logout={vi.fn()} busy={false}/></MemoryRouter>);
    expect(screen.getByRole('heading',{name:'Pregled sustava',level:1})).toBeTruthy();
    expect(Boolean(screen.queryByRole('navigation',{name:'Mobilna Superadmin navigacija'}))).toBe(mobile);
    expect(Boolean(screen.queryByRole('navigation',{name:'Superadmin navigacija'}))).toBe(!mobile);
    expect(Boolean(screen.queryByRole('button',{name:'Odjavi se'}))).toBe(!mobile);
  });
});
