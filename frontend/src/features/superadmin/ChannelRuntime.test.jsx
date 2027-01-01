import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import ChannelsPage from './ChannelsPage';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const row={id:'c1',name:'Sandbox',phone_number:'+12025550199',provider:'whapi',channel_type:'dedicated',status:'active',salons:[],runtime:{status:'running',last_tick_at:'2027-01-01T18:00:00Z'}};
const reply=body=>({ok:true,status:200,json:async()=>body});
function show(){render(<WorkspaceContext.Provider value={{onLogout:vi.fn()}}><ChannelsPage/></WorkspaceContext.Provider>);}
it('separates worker status from configuration and delivery',async()=>{
  vi.stubGlobal('fetch',vi.fn(async(url,opts)=>reply(opts.method==='POST'?{configuration_verified:true,checks:{token:'ok',webhook_secret:'ok',independent_credentials:'ok',provider_health:'ok',channel_identity:'ok',phone_identity:'ok'}}:{channels:[row],available_salons:[]})));
  show();await screen.findByText('Sandbox');expect(screen.getByText('Radi')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Provjeri konfiguraciju'}));await screen.findByText('Konfiguracija potvrđena');expect(screen.getByText('6/6 provjera')).toBeTruthy();expect(screen.getByText(/Webhook isporuka nije provjerena/)).toBeTruthy();
});
it('does not assume worker runs when static mode provides no status',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>reply({channels:[{...row,runtime:undefined}],available_salons:[]})));
  show();await screen.findByText('Sandbox');expect(screen.getByText('Nije praćen')).toBeTruthy();expect(screen.queryByText('Radi')).toBeNull();
});
