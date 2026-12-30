import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {render,screen,fireEvent,waitFor,cleanup} from '@testing-library/react';
import {WorkspaceContext} from '../workspace/WorkspaceContext';
import SettingsPage from './SettingsPage';
import ProfilePage from './ProfilePage';
import {settingsRequest} from './settingsApi';
import {authApi} from '../auth/authApi';
vi.mock('./settingsApi',()=>({settingsRequest:vi.fn()}));
vi.mock('../auth/authApi',()=>({authApi:{changePassword:vi.fn(),logoutAll:vi.fn()}}));
const workspace={tenant_id:'t',salon_id:'s'},onLogout=vi.fn();
const settings={name:'Salon',city:'Mostar',address:null,country:'BA',currency:'BAM',timezone:'Europe/Sarajevo',reminder_enabled:false,lead_minutes:1440,version:'one'};
function show(Component){render(<WorkspaceContext.Provider value={{workspace,role:'owner',user:{full_name:'Owner',email:'owner@example.com'},onLogout}}><Component/></WorkspaceContext.Provider>);}
beforeEach(()=>{vi.clearAllMocks();settingsRequest.mockResolvedValue(settings);authApi.changePassword.mockResolvedValue(null);});afterEach(cleanup);
it('enables reminders and sends versioned settings',async()=>{show(SettingsPage);await screen.findByText('Podaci salona');fireEvent.click(screen.getByLabelText('Šalji WhatsApp podsjetnike'));fireEvent.change(screen.getByLabelText('Pošalji prije termina'),{target:{value:'120'}});fireEvent.click(screen.getByRole('button',{name:'Spremi promjene'}));await waitFor(()=>expect(settingsRequest).toHaveBeenCalledWith(workspace,{body:{name:'Salon', currency: "BAM",city:'Mostar',address:null,reminder_enabled:'yes',lead_minutes:'120',version:'one'}}));});
it('changes password then clears the local session',async()=>{show(ProfilePage);fireEvent.change(screen.getByLabelText('Trenutna lozinka'),{target:{value:'Old!123'}});fireEvent.change(screen.getByLabelText('Nova lozinka',{exact:true}),{target:{value:'New!123456'}});fireEvent.change(screen.getByLabelText('Ponovi novu lozinku'),{target:{value:'New!123456'}});fireEvent.click(screen.getByRole('button',{name:'Promijeni lozinku'}));await waitFor(()=>expect(onLogout).toHaveBeenCalled());expect(authApi.changePassword).toHaveBeenCalledWith('Old!123','New!123456');});
