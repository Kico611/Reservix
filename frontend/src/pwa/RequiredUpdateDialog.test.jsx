import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import RequiredUpdateDialog from './RequiredUpdateDialog';
import PwaControls from './PwaControls';
import {usePwaUpdate} from './usePwaUpdate';
vi.mock('./usePwaUpdate',()=>({usePwaUpdate:vi.fn()}));
afterEach(()=>{cleanup();vi.clearAllMocks();});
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
