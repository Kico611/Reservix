import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import ChannelsPage from './ChannelsPage';
const salon={id:'s1',name:'Test Salon',city:'Mostar',tenant_name:'Test tenant'};
const shared={id:'c1',name:'Shared test',phone_number:'+38760000000',provider:'whapi',channel_type:'shared',status:'active',salons:[]};
const dedicated={...shared,id:'c2',name:'Pro test',channel_type:'dedicated',salons:[{...salon,id:'s2',name:'Existing salon',available:true}],previously_assigned:true};
const data={channels:[shared,dedicated],available_salons:[salon]};
const reply=(body,status=200)=>({ok:status<400,status,json:async()=>body});
let mock;
beforeEach(()=>{mock=vi.fn().mockResolvedValue(reply(data));vi.stubGlobal('fetch',mock);});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
function show(){render(<WorkspaceContext.Provider value={{onLogout:vi.fn()}}><ChannelsPage/></WorkspaceContext.Provider>);}
it('lists channels and blocks linking an occupied Pro number',async()=>{show();await screen.findByText('Pro test');const buttons=screen.getAllByRole('button',{name:'Poveži salon'});expect(buttons[0].disabled).toBe(false);expect(buttons[1].disabled).toBe(true);fireEvent.change(screen.getByLabelText('Paket'),{target:{value:'shared'}});expect(screen.queryByText('Pro test')).toBeNull();});
it('requires confirmation and sends only salon id',async()=>{show();await screen.findByText('Shared test');fireEvent.click(screen.getAllByRole('button',{name:'Poveži salon'})[0]);const dialog=screen.getByRole('dialog');fireEvent.change(within(dialog).getByLabelText('Salon'),{target:{value:'s1'}});expect(mock.mock.calls.some(c=>c[1]?.method==='POST')).toBe(false);fireEvent.click(within(dialog).getByRole('button',{name:'Potvrdi povezivanje'}));await screen.findByText('Salon je povezan s kanalom.');const call=mock.mock.calls.find(c=>c[0]==='/api/superadmin/channels/c1/link');expect(JSON.parse(call[1].body)).toEqual({salon_id:'s1'});});
it('keeps modal open on busy outbox',async()=>{mock.mockImplementation(async(url,opts)=>opts.method==='POST'?reply({detail:'channel_outbox_busy'},409):reply(data));show();await screen.findByText('Shared test');fireEvent.click(screen.getAllByRole('button',{name:'Poveži salon'})[0]);const dialog=screen.getByRole('dialog');fireEvent.change(within(dialog).getByLabelText('Salon'),{target:{value:'s1'}});fireEvent.click(within(dialog).getByRole('button',{name:'Potvrdi povezivanje'}));expect((await within(dialog).findByRole('alert')).textContent).toContain('čekaju slanje');});
