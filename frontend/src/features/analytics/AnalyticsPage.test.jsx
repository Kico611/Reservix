import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,cleanup,waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import AnalyticsPage from './AnalyticsPage';
import {analyticsRequest} from './analyticsApi';
vi.mock('./analyticsApi',()=>({analyticsRequest:vi.fn()}));
const workspace={tenant_id:'t',salon_id:'s'};
const result={first:'2027-01-01',last:'2027-01-02',currency:'BAM',total:2,unique_customers:1,counts:{completed:1,confirmed:1,cancelled:0,no_show:0},sources:{whatsapp:1,admin:1,import:0},completed_values:[{currency:'BAM',amount:'20.00'}],unpriced_completed:0,completed_minutes:30,booked_minutes:60,series_unit:'day',series:[{date:'2027-01-01',total:2,completed:1}],services:[],employees:[]};
beforeEach(()=>{analyticsRequest.mockReset();analyticsRequest.mockResolvedValue(result);});afterEach(cleanup);
function show(){render(<MemoryRouter><WorkspaceContext.Provider value={{workspace,onLogout:vi.fn(),refresh:vi.fn()}}><AnalyticsPage/></WorkspaceContext.Provider></MemoryRouter>);}
it('displays completed value and switches preset',async()=>{show();expect(await screen.findByText('20,00 KM')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Prošli mjesec'}));await waitFor(()=>expect(analyticsRequest).toHaveBeenCalledWith(workspace,{period:'last_month'},expect.anything()));});
it('applies custom dates explicitly',async()=>{show();await screen.findByText('20,00 KM');fireEvent.click(screen.getByRole('button',{name:'Odaberi datume'}));fireEvent.change(screen.getByLabelText('Od'),{target:{value:'2026-12-01'}});fireEvent.change(screen.getByLabelText('Do'),{target:{value:'2026-12-31'}});fireEvent.click(screen.getByRole('button',{name:'Prikaži'}));await waitFor(()=>expect(analyticsRequest).toHaveBeenCalledWith(workspace,{period:'custom',first:'2026-12-01',last:'2026-12-31'},expect.anything()));});
