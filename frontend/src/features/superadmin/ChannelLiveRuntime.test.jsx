import {afterEach,expect,it,vi} from 'vitest';
import {act,cleanup,render,screen} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import ChannelsPage from './ChannelsPage';
afterEach(()=>{cleanup();vi.useRealTimers();vi.unstubAllGlobals();vi.restoreAllMocks();});
const row={id:'c1',name:'Sandbox',phone_number:'+12025550199',provider:'whapi',channel_type:'dedicated',status:'active',version:'v1',salons:[]};
const reply=runtime=>({ok:true,status:200,json:async()=>({channels:[{...row,runtime}],available_salons:[]})});
async function show(){await act(async()=>{render(<WorkspaceContext.Provider value={{onLogout:vi.fn()}}><ChannelsPage/></WorkspaceContext.Provider>);});}
it('refreshes stale runtime state without manual reload',async()=>{
  vi.useFakeTimers();vi.spyOn(document,'visibilityState','get').mockReturnValue('visible');
  const fetch=vi.fn().mockResolvedValueOnce(reply({status:'inactive'})).mockResolvedValue(reply({status:'running'}));vi.stubGlobal('fetch',fetch);
  await show();expect(screen.getByText('Kanal nije aktivan')).toBeTruthy();
  await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});
  expect(screen.getByText('Radi')).toBeTruthy();expect(screen.queryByText('Kanal nije aktivan')).toBeNull();expect(fetch).toHaveBeenCalledTimes(2);
});
it('renders independent scheduler states',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue(reply({status:'running',schedulers:{health:{status:'running'},reminders:{status:'not_applicable'},reconciliation:{status:'waiting'}}})));
  await show();expect(screen.getByText('Health')).toBeTruthy();expect(screen.getByText('Samo Pro')).toBeTruthy();expect(screen.getByText('Čeka provjeru')).toBeTruthy();
});
it('does not overlap pending refreshes and aborts when leaving',async()=>{
  vi.useFakeTimers();vi.spyOn(document,'visibilityState','get').mockReturnValue('visible');
  const fetch=vi.fn().mockResolvedValueOnce(reply({status:'running'})).mockImplementation(()=>new Promise(()=>{}));vi.stubGlobal('fetch',fetch);
  await show();await act(async()=>{await vi.advanceTimersByTimeAsync(20000);});expect(fetch).toHaveBeenCalledTimes(2);
  const signal=fetch.mock.calls[1][1].signal;cleanup();expect(signal.aborted).toBe(true);
});
