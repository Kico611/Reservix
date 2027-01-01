import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import ChannelsPage from './ChannelsPage';
const data={channels:[],available_salons:[]};
const reply=(body,status=200)=>({ok:status<400,status,json:async()=>body});
let mock;
beforeEach(()=>{mock=vi.fn().mockResolvedValue(reply(data));vi.stubGlobal('fetch',mock);});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
function show(){render(<WorkspaceContext.Provider value={{onLogout:vi.fn()}}><ChannelsPage/></WorkspaceContext.Provider>);}
async function fill(){show();await screen.findByText('Nema rezultata.');fireEvent.click(screen.getByRole('button',{name:'Novi kanal'}));const d=screen.getByRole('dialog');fireEvent.change(within(d).getByLabelText('Naziv kanala'),{target:{value:'TEST Basic'}});fireEvent.change(within(d).getByLabelText('WhatsApp broj'),{target:{value:'+12025550199'}});fireEvent.change(within(d).getByLabelText('Whapi Channel ID'),{target:{value:'TEST-DRAFT'}});return d;}
it('creates draft with metadata only and displays setup instructions',async()=>{
  const row={id:'c1',name:'TEST Basic',phone_number:'+12025550199',provider:'whapi',channel_type:'shared',status:'inactive',salons:[],setup:{token_env:'RESERVIX_WHATSAPP_TEST',webhook_secret_env:'RESERVIX_WEBHOOK_SECRET_TEST',webhook_path:'/webhook/v2/c1'}};
  let created=false;mock.mockImplementation(async(url,opts)=>{if(opts.method==='POST'){created=true;return reply(row,201);}return reply(created?{channels:[row],available_salons:[]}:data);});
  const d=await fill();fireEvent.click(within(d).getByRole('button',{name:'Kreiraj neaktivan kanal'}));await screen.findByText('TEST Basic');
  const call=mock.mock.calls.find(c=>c[1]?.method==='POST');expect(call[0]).toBe('/api/superadmin/channels');expect(JSON.parse(call[1].body)).toEqual({name:'TEST Basic',phone_number:'+12025550199',provider_channel_id:'TEST-DRAFT',channel_type:'shared'});
  expect(screen.getByText('RESERVIX_WHATSAPP_TEST')).toBeTruthy();expect(screen.getByRole('button',{name:'Poveži salon'}).disabled).toBe(true);
});
it('retains draft form on duplicate provider id',async()=>{
  mock.mockImplementation(async(url,opts)=>opts.method==='POST'?reply({detail:'duplicate_provider_id'},409):reply(data));const d=await fill();fireEvent.click(within(d).getByRole('button',{name:'Kreiraj neaktivan kanal'}));expect((await within(d).findByRole('alert')).textContent).toContain('Whapi Channel ID');expect(within(d).getByLabelText('Naziv kanala').value).toBe('TEST Basic');
});
