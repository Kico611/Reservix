import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {useConfirm} from './useConfirm';
function Example({onResult}){const ask=useConfirm();return <button onClick={async()=>onResult(await ask('Postojeće rezervacije ostaju.',{title:'Uključiti ručnu objavu?',confirmLabel:'Uključi'}))}>Promijeni</button>;}
afterEach(cleanup);
describe('custom confirmation',()=>{
  it('confirms only after an explicit button click',async()=>{const result=vi.fn();render(<Example onResult={result}/>);fireEvent.click(screen.getByRole('button',{name:'Promijeni'}));const modal=screen.getByRole('dialog',{name:'Uključiti ručnu objavu?'});expect(result).not.toHaveBeenCalled();fireEvent.click(within(modal).getByRole('button',{name:'Uključi'}));await waitFor(()=>expect(result).toHaveBeenCalledWith(true));expect(screen.queryByRole('dialog')).toBeNull();});
  it('cancels without authorizing the action',async()=>{const result=vi.fn();render(<Example onResult={result}/>);fireEvent.click(screen.getByRole('button',{name:'Promijeni'}));fireEvent.click(screen.getByRole('button',{name:'Odustani'}));await waitFor(()=>expect(result).toHaveBeenCalledWith(false));});
  it('cancels on Escape and restores focus',async()=>{const result=vi.fn();render(<Example onResult={result}/>);const trigger=screen.getByRole('button',{name:'Promijeni'});trigger.focus();fireEvent.click(trigger);fireEvent(screen.getByRole('dialog'),new Event('cancel',{cancelable:true}));await waitFor(()=>expect(result).toHaveBeenCalledWith(false));expect(document.activeElement).toBe(trigger);});
  it('cleans up a pending dialog when its owner unmounts',async()=>{const result=vi.fn();const page=render(<Example onResult={result}/>);fireEvent.click(screen.getByRole('button',{name:'Promijeni'}));page.unmount();await waitFor(()=>expect(result).toHaveBeenCalledWith(false));expect(screen.queryByRole('dialog')).toBeNull();});
});
