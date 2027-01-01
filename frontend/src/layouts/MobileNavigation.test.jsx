import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {MemoryRouter,useLocation} from 'react-router-dom';
import {navigationFor} from '../features/workspace/workspacePolicy';
import MobileNavigation from './MobileNavigation';

afterEach(cleanup);
function Location(){const location=useLocation();return <output aria-label="Trenutna ruta">{location.pathname}</output>;}
function show(role,path='/calendar'){
  const logout=vi.fn();
  render(<MemoryRouter initialEntries={[path]}><MobileNavigation menu={navigationFor(role)} role={role} onLogout={logout} busy={false}/><Location/></MemoryRouter>);
  return logout;
}
describe('mobile navigation',()=>{
  it('owner sees primary links and remaining allowed links in More',()=>{
    show('owner');
    const nav=screen.getByRole('navigation',{name:'Mobilna navigacija'});
    expect(within(nav).getAllByRole('link')).toHaveLength(3);
    expect(within(nav).getByRole('link',{name:'Kalendar'}).getAttribute('aria-current')).toBe('page');
    expect(screen.queryByRole('link',{name:'Usluge'})).toBeNull();
    fireEvent.click(within(nav).getByRole('button',{name:'Više'}));
    const sheet=screen.getByRole('dialog',{name:'Više'});
    for(const name of ['Zaposlenici','Usluge','Klijenti','Statistika','Postavke','Moj profil']) expect(within(sheet).getByRole('link',{name})).toBeTruthy();
    fireEvent.click(within(sheet).getByRole('link',{name:'Usluge'}));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByLabelText('Trenutna ruta').textContent).toBe('/services');
  });
  it('employee sees only allowed links',()=>{
    show('employee');
    const nav=screen.getByRole('navigation',{name:'Mobilna navigacija'});
    expect(within(nav).getAllByRole('link')).toHaveLength(4);
    expect(within(nav).getByRole('link',{name:'Profil'})).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Više'})).toBeNull();
    expect(screen.queryByRole('link',{name:'Zaposlenici'})).toBeNull();
  });
  it('closes the sheet and delegates logout to the existing handler',()=>{
    const logout=show('owner');
    fireEvent.click(screen.getByRole('button',{name:'Više'}));
    fireEvent.click(screen.getByRole('button',{name:'Odjavi se'}));
    expect(logout).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('closes the sheet without changing route',()=>{
    show('owner');fireEvent.click(screen.getByRole('button',{name:'Više'}));
    fireEvent.click(screen.getByRole('button',{name:'Zatvori izbornik'}));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByLabelText('Trenutna ruta').textContent).toBe('/calendar');
  });
});
