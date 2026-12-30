import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,waitFor,cleanup,within} from '@testing-library/react';
import ServicesPage from './ServicesPage';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import {serviceRequest} from './serviceApi';
vi.mock('./serviceApi',()=>({serviceRequest:vi.fn()}));
const workspace={tenant_id:'t',salon_id:'s',role:'owner'};
const data={currency:'BAM',employees:[{id:'e',name:'Marko',active:true}],services:[]};
beforeEach(()=>{serviceRequest.mockReset();serviceRequest.mockResolvedValue(data);});
afterEach(cleanup);
it('saves a service with an employee override',async()=>{
  const context={workspace,onLogout:vi.fn(),refresh:vi.fn()};
  render(<WorkspaceContext.Provider value={context}><ServicesPage/></WorkspaceContext.Provider>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'+ Dodaj uslugu'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'+ Dodaj uslugu'}));
  fireEvent.change(screen.getByLabelText('Naziv usluge'),{target:{value:'Šišanje'}});
  fireEvent.change(screen.getByLabelText('Cijena (BAM)',{exact:true}),{target:{value:'20,50'}});
  fireEvent.click(screen.getByLabelText('Marko',{exact:true}));
  fireEvent.change(screen.getByLabelText('Posebno trajanje (min)'),{target:{value:'45'}});
  fireEvent.click(screen.getByRole('button',{name:'Spremi uslugu'}));
  await waitFor(()=>expect(serviceRequest).toHaveBeenCalledWith(workspace,'',{body:{name:'Šišanje', currency: "BAM",description:null,duration_minutes:30,price:'20.50',active:true,assignments:[{employee_id:'e',custom_duration_minutes:45,custom_price:null}]}}));
});

it('opens and dismisses the service dialog without saving',async()=>{
  render(<WorkspaceContext.Provider value={{workspace,onLogout:vi.fn(),refresh:vi.fn()}}><ServicesPage/></WorkspaceContext.Provider>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'+ Dodaj uslugu'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'+ Dodaj uslugu'}));
  const dialog=screen.getByRole('dialog',{name:'Obrazac usluge'});
  fireEvent.change(within(dialog).getByLabelText('Naziv usluge'),{target:{value:'Nespremljeno'}});
  fireEvent.click(within(dialog).getByRole('button',{name:'Odustani'}));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(serviceRequest.mock.calls.some(call=>call[2]?.body)).toBe(false);
});
it('shows a failed service save inside the open dialog',async()=>{
  serviceRequest.mockImplementation((_w,_path,opts)=>opts?.body?Promise.reject(Object.assign(new Error('Neispravan unos'),{status:400})):Promise.resolve(data));
  render(<WorkspaceContext.Provider value={{workspace,onLogout:vi.fn(),refresh:vi.fn()}}><ServicesPage/></WorkspaceContext.Provider>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'+ Dodaj uslugu'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'+ Dodaj uslugu'}));
  const dialog=screen.getByRole('dialog',{name:'Obrazac usluge'});
  fireEvent.change(within(dialog).getByLabelText('Naziv usluge'),{target:{value:'Šišanje'}});
  fireEvent.click(within(dialog).getByRole('button',{name:'Spremi uslugu'}));
  expect((await within(dialog).findByRole('alert')).textContent).toContain('Neispravan unos');
  expect(within(dialog).getByLabelText('Naziv usluge').value).toBe('Šišanje');
});
