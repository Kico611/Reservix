import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import {MonitoringPage,IncidentsPage} from './OperationsPages';
const monitor={status:'not_running',last_run_at:null,run_count:0};
const common={as_of:'2027-01-01T12:00:00Z',monitor};
const show=page=>render(<MemoryRouter><WorkspaceContext.Provider value={{onLogout:vi.fn()}}>{page}</WorkspaceContext.Provider></MemoryRouter>);
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('does not show monitoring as healthy when it is off',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:true,json:async()=>({...common,channels:[]})}));show(<MonitoringPage/>);
  await screen.findByText('Nije pokrenut');expect(screen.getByText(/Nije potvrđeno da monitoring/)).toBeTruthy();
});
it('filters incidents using the protected endpoint',async()=>{
  const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({...common,counts:{critical:0,warning:0},total:0,offset:0,limit:50,items:[]})});vi.stubGlobal('fetch',fetch);show(<IncidentsPage/>);
  await screen.findByText('Otvoreni kritični');fireEvent.change(screen.getByLabelText('Ozbiljnost'),{target:{value:'critical'}});
  await waitFor(()=>expect(fetch.mock.calls.some(([url])=>url.includes('severity=critical'))).toBe(true));
});
