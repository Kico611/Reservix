import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import PlatformDashboardPage from './PlatformDashboardPage';

const data={as_of:'2027-01-01T12:00:00Z',timezone:'Europe/Sarajevo',salons:{total:3,active:2,basic:1,pro:0,mixed:0,without_active_channel:1},accounts:{total:4,active:3,owners:1,employees:2},channels:{active:1,inactive:1,suspended:0},appointments:{today:2,days:Array.from({length:7},(_,i)=>({date:`2026-12-${25+i}`,count:i===6?2:0}))},health:{authorized:0,unverified:1,unhealthy:0},workers:{running:0,unverified:1,attention:0},blocked_channels:0,outbox:{pending:0,sending:0,failed_24h:0,unknown_24h:0},alerts:{warning:0,critical:0,monitor_status:'not_running',last_monitor_at:null},events:[]};
const show=()=>render(<MemoryRouter><WorkspaceContext.Provider value={{onLogout:vi.fn()}}><PlatformDashboardPage/></WorkspaceContext.Provider></MemoryRouter>);
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe('Platform dashboard',()=>{
  it('shows real counters and does not claim unverified monitoring is healthy',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>data}));
    show();
    await screen.findByRole('heading',{name:'Stanje sustava'});
    expect(screen.getByRole('link',{name:/Aktivni saloni/}).getAttribute('href')).toBe('/superadmin/tenants');
    expect(screen.getByText('Nije pokrenut')).toBeTruthy();
    expect(screen.getByText(/monitoring nije svježe potvrđen/i)).toBeTruthy();
    expect(screen.getAllByRole('listitem')).toHaveLength(7);
  });
  it('retains last result but labels it stale if refresh fails',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce({ok:true,json:async()=>data}).mockResolvedValueOnce({ok:false,status:503}));
    show();
    await screen.findByRole('heading',{name:'Stanje sustava'});
    await waitFor(()=>expect(screen.getByRole('button',{name:'Osvježi'}).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button',{name:'Osvježi'}));
    await screen.findByRole('alert');
    expect(screen.getByText(/zastarjeli podaci/i)).toBeTruthy();
    expect(screen.getByText('Nije potvrđeno')).toBeTruthy();
  });
});
