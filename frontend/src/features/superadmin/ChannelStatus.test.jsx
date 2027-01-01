import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import ChannelsPage from './ChannelsPage';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const row={id:'c1',name:'Sandbox',phone_number:'+12025550199',provider:'whapi',channel_type:'dedicated',status:'active',version:'v1',salons:[],runtime:{status:'running'}};
const reply=(body,status=200)=>({ok:status<400,status,json:async()=>body});
function show(){render(<WorkspaceContext.Provider value={{onLogout:vi.fn()}}><ChannelsPage/></WorkspaceContext.Provider>);}
it('confirms deactivation and submits expected version',async()=>{
  const mock=vi.fn(async(url,opts)=>opts.method==='POST'?reply({status:'inactive'}):reply({channels:[row],available_salons:[]}));vi.stubGlobal('fetch',mock);
  show();await screen.findByText('Sandbox');fireEvent.click(screen.getByRole('button',{name:'Deaktiviraj kanal'}));
  const dialog=screen.getByRole('dialog');expect(mock.mock.calls.some(c=>c[1].method==='POST')).toBe(false);
  fireEvent.click(within(dialog).getByRole('button',{name:'Potvrdi deaktivaciju'}));await screen.findByText('Kanal je deaktiviran. Worker će dovršiti zaustavljanje.');
  const call=mock.mock.calls.find(c=>c[0]==='/api/superadmin/channels/c1/status');expect(JSON.parse(call[1].body)).toEqual({status:'inactive',version:'v1',webhook_confirmed:'no'});
});
it('requires explicit webhook confirmation for activation',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>reply({channels:[{...row,status:'inactive',runtime:{status:'inactive'}}],available_salons:[]})));
  show();await screen.findByText('Sandbox');fireEvent.click(screen.getByRole('button',{name:'Aktiviraj kanal'}));
  const dialog=screen.getByRole('dialog');const confirm=within(dialog).getByRole('button',{name:'Potvrdi aktivaciju'});expect(confirm.disabled).toBe(true);
  fireEvent.click(within(dialog).getByRole('checkbox'));expect(confirm.disabled).toBe(false);
});
it('disables changes outside the dynamic runtime',async()=>{
  vi.stubGlobal('fetch',vi.fn(async()=>reply({channels:[{...row,runtime:undefined}],available_salons:[]})));
  show();await screen.findByText('Sandbox');expect(screen.getByRole('button',{name:'Deaktiviraj kanal'}).disabled).toBe(true);
});
