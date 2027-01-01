import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import RequiredUpdateDialog from './RequiredUpdateDialog';
import PwaControls from './PwaControls';
import {usePwaUpdate} from './usePwaUpdate';
vi.mock('./usePwaUpdate',()=>({usePwaUpdate:vi.fn()}));
const originalStandalone = Object.getOwnPropertyDescriptor(navigator,'standalone');
beforeEach(()=>{
  vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  Object.defineProperty(navigator,'standalone',{configurable:true,value:false});
});
afterEach(()=>{
  cleanup();vi.clearAllMocks();vi.unstubAllGlobals();
  if(originalStandalone)Object.defineProperty(navigator,'standalone',originalStandalone);
  else delete navigator.standalone;
});
it('requires a waiting update and cannot be cancelled',()=>{
  const update=vi.fn();render(<RequiredUpdateDialog status="update" online onUpdate={update} onCheck={vi.fn()}/>);
  const dialog=screen.getByRole('dialog');
  const cancel=new Event('cancel',{cancelable:true});dialog.dispatchEvent(cancel);
  expect(cancel.defaultPrevented).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Ažuriraj aplikaciju'}));expect(update).toHaveBeenCalledTimes(1);
});
it('blocks login content while update is pending; restores it only when ready',()=>{
  const mock={status:'update',message:'',check:vi.fn(),apply:vi.fn()};usePwaUpdate.mockReturnValue(mock);
  const view=render(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  expect(screen.getByText('Prijava').closest('[inert]')).not.toBeNull();
  expect(screen.getByRole('dialog')).toBeTruthy();
  usePwaUpdate.mockReturnValue({...mock,status:'ready'});
  view.rerender(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  expect(screen.getByText('Prijava').closest('[inert]')).toBeNull();expect(screen.queryByRole('dialog')).toBeNull();
});
it('keeps active panel usable when an update is found',()=>{
  usePwaUpdate.mockReturnValue({status:'update',message:'',check:vi.fn(),apply:vi.fn()});
  render(<PwaControls enabled mandatory={false}>{blocked=><button disabled={blocked}>Rezervacije</button>}</PwaControls>);
  expect(screen.queryByRole('dialog')).toBeNull();expect(screen.getByText('Rezervacije').disabled).toBe(false);
});
it('allows retry after a failed check',()=>{
  const check=vi.fn();render(<RequiredUpdateDialog status="error" online onCheck={check}/>);
  fireEvent.click(screen.getByRole('button',{name:'Pokušaj ponovno'}));expect(check).toHaveBeenCalledTimes(1);
});

// Reservix: browser/PWA distinction regression tests v1
it.each(['checking','update','reload','applying','error'])('does not block a browser tab or show update UI when status is %s', (status)=>{
  vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  usePwaUpdate.mockReturnValue({status,message:'Update check error',check:vi.fn(),apply:vi.fn()});
  render(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  expect(screen.getByText('Prijava').disabled).toBe(false);
  expect(screen.getByText('Prijava').closest('[inert]')).toBeNull();
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByRole('button',{name:/Ažuriraj aplikaciju|Ažuriranje/})).toBeNull();
  expect(screen.queryByText('Update check error')).toBeNull();
  expect(usePwaUpdate).toHaveBeenLastCalledWith(true,false);
});
it('does not turn the original browser tab into standalone mode after installation',()=>{
  vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  usePwaUpdate.mockReturnValue({status:'update',message:'',check:vi.fn(),apply:vi.fn()});
  render(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  act(()=>window.dispatchEvent(new Event('appinstalled')));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByRole('button',{name:'Ažuriraj aplikaciju'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Kako instalirati?'})).toBeNull();
  expect(screen.getByText('Prijava').disabled).toBe(false);
});
it('still recognizes iOS standalone even without display-mode support',()=>{
  vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  Object.defineProperty(navigator,'standalone',{configurable:true,value:true});
  usePwaUpdate.mockReturnValue({status:'update',message:'',check:vi.fn(),apply:vi.fn()});
  render(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  expect(screen.getByRole('dialog')).toBeTruthy();
  expect(screen.getByText('Prijava').disabled).toBe(true);
  expect(usePwaUpdate).toHaveBeenLastCalledWith(true,true);
});
it('retains nonblocking update notice inside an already admitted standalone panel',()=>{
  const apply=vi.fn();
  usePwaUpdate.mockReturnValue({status:'update',message:'',check:vi.fn(),apply});
  render(<PwaControls enabled mandatory={false}>{blocked=><button disabled={blocked}>Rezervacije</button>}</PwaControls>);
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByText('Rezervacije').disabled).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Ažuriraj aplikaciju'}));
  expect(apply).toHaveBeenCalledTimes(1);
});
