import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import DashboardPage from './DashboardPage';
import {loadDashboard} from './dashboardApi';
vi.mock('./dashboardApi',()=>({loadDashboard:vi.fn()}));
const owner={role:'owner',tenant_id:'a',salon_id:'s',salon_name:'Test salon'};
const employee={...owner,role:'employee',employee_id:'e',employee_name:'Test radnik'};
const data={date:'2026-12-28',timezone:'Europe/Sarajevo',generated_at:'2026-12-28T09:00:00Z',counts:{confirmed:2,completed:1,cancelled:0,no_show:0},capacity_minutes:480,occupied_minutes:90,remaining_free_minutes:240, remaining_appointments: 2,occupancy_percent:18.8,active_employees:1,booking_values:[{currency:'BAM',amount:'60.00'}],unpriced_count:0,upcoming:[]};
function show(w=owner) {const onLogout=vi.fn(),refresh=vi.fn();render(<MemoryRouter><WorkspaceContext.Provider value={{role:w.role,workspace:w,onLogout,refresh}}><DashboardPage/></WorkspaceContext.Provider></MemoryRouter>);return {onLogout,refresh};}
beforeEach(()=>vi.resetAllMocks());afterEach(cleanup);
describe('dashboard',()=>{
  it('shows actual owner values and empty state',async()=>{loadDashboard.mockResolvedValue(data);show();await screen.findByText('Test salon');expect(screen.getByText('60,00 BAM')).toBeTruthy();const remainingCard = screen.getByText('Preostali termini danas').closest('article');
    expect(remainingCard).toBeTruthy();
    expect(remainingCard.querySelector('strong').textContent).toBe(String(data.remaining_appointments));
    expect(screen.getByText('Termini koji tek slijede')).toBeTruthy();expect(screen.getByText('Nema nadolazećih potvrđenih rezervacija.')).toBeTruthy();});
  it('employee does not see money',async()=>{loadDashboard.mockResolvedValue({...data,booking_values:null,unpriced_count:null});show(employee);await screen.findByText('Test radnik');expect(screen.queryByText('Vrijednost rezervacija')).toBeNull();expect(loadDashboard.mock.calls[0][0]).toEqual(employee);});
  it('refreshes after error',async()=>{loadDashboard.mockRejectedValueOnce(new Error('Test error')).mockResolvedValue(data);show();await screen.findByText('Test error');fireEvent.click(screen.getByRole('button',{name:'Pokušaj ponovno'}));await screen.findByText('Test salon');expect(loadDashboard).toHaveBeenCalledTimes(2);});
  it('handles expired session',async()=>{loadDashboard.mockRejectedValue(Object.assign(new Error('Expired'),{status:401}));const {onLogout}=show();await waitFor(()=>expect(onLogout).toHaveBeenCalledTimes(1));});
  it('refreshes access after forbidden',async()=>{loadDashboard.mockRejectedValue(Object.assign(new Error('Forbidden'),{status:403}));const {refresh}=show();await screen.findByText('Forbidden');fireEvent.click(screen.getByRole('button',{name:'Osvježi pristup'}));expect(refresh).toHaveBeenCalledTimes(1);});
});
