import {afterEach,it,expect,vi} from 'vitest';
import {calendarRequest} from './calendarApi';
const scope={tenant_id:'t',salon_id:'s',role:'employee',employee_id:'e'};
afterEach(()=>vi.unstubAllGlobals());
it('includes employee scope and never stores credentials',async()=>{const fetch=vi.fn().mockResolvedValue({ok:true,json:async()=>({days:[]})});vi.stubGlobal('fetch',fetch);await calendarRequest(scope,'calendar',{view:'week'});expect(fetch.mock.calls[0][0]).toContain('employee_id=e');expect(fetch.mock.calls[0][1]).toMatchObject({credentials:'include',cache:'no-store',method:'GET'});});
it('maps denied writes and uses JSON',async()=>{const fetch=vi.fn().mockResolvedValue({ok:false,status:403});vi.stubGlobal('fetch',fetch);await expect(calendarRequest({...scope,role:'owner'},'appointments/a/status',{}, {body:{status:'cancelled'}})).rejects.toMatchObject({status:403});expect(fetch.mock.calls[0][1]).toMatchObject({method:'POST',body:'{"status":"cancelled"}'});});
