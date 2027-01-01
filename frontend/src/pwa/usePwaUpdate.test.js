import {expect,it} from 'vitest';
import {waitForInstall} from './usePwaUpdate';
class Worker extends EventTarget{state='installing';transition(state){this.state=state;this.dispatchEvent(new Event('statechange'));}}
it('waits until a worker installs',async()=>{const worker=new Worker();const result=waitForInstall({installing:worker},1000);worker.transition('installed');await expect(result).resolves.toBeUndefined();});
it('rejects redundant workers',async()=>{const worker=new Worker();const result=waitForInstall({installing:worker},1000);worker.transition('redundant');await expect(result).rejects.toThrow('Installation failed');});
it('returns immediately without an installing worker',async()=>{await expect(waitForInstall({installing:null})).resolves.toBeUndefined();});
