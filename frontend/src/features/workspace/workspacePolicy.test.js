import {describe,expect,it} from 'vitest';
import {navigationFor,roleFor,selectWorkspace,workspaceKey} from './workspacePolicy';
const owner={tenant_id:'a',salon_id:'s1',role:'owner',employee_id:null};
const worker={tenant_id:'b',salon_id:'s2',role:'employee',employee_id:'e1'};
const directory={is_super_admin:false,workspaces:[owner,worker]};
const ids=role=>navigationFor(role).map(x=>x.id);
describe('workspace permissions and selection',()=>{
  it('owner has business modules, not platform modules',()=>{expect(ids('owner')).toContain('employees');expect(ids('owner')).not.toContain('channels');expect(ids('owner')).not.toContain('appointments');expect(ids('owner')).toContain('calendar');});
  it('employee sees only own modules',()=>expect(ids('employee')).toEqual(['dashboard','calendar','working-hours','profile']));
  it('platform and unassigned are separate',()=>{expect(ids('superadmin')).toContain('channels');expect(ids('superadmin')).not.toContain('employees');expect(ids('unassigned')).toEqual(['profile']);});
  it('scope key controls role, not global owner status',()=>{expect(roleFor(directory,selectWorkspace(directory,workspaceKey(worker)))).toBe('employee');});
  it('invalid selection falls back only to allowed scope',()=>expect(selectWorkspace(directory,'foreign')).toBe(owner));
  it('empty and superadmin scopes never choose a salon',()=>{expect(selectWorkspace({is_super_admin:false,workspaces:[]},'')).toBeNull();expect(selectWorkspace({...directory,is_super_admin:true},'')).toBeNull();});
});
