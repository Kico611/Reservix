import {vi} from 'vitest';
import {authApi} from './authApi';

const profile = {id:'synthetic-id', is_super_admin:false, memberships:[]};
const reply = (status, body) => ({ok:status>=200 && status<300, status, json:async()=>body});
const originalFetch = global.fetch;
afterEach(()=>{global.fetch=originalFetch;});

test('login sends remember_me and uses cookie credentials', async()=>{
  global.fetch=vi.fn().mockResolvedValue(reply(200,profile));
  await expect(authApi.login('user@example.com','test password',true)).resolves.toEqual(profile);
  const [url, options]=global.fetch.mock.calls[0];
  expect(url).toBe('/api/auth/login');
  expect(options.credentials).toBe('include');
  expect(options.cache).toBe('no-store');
  expect(JSON.parse(options.body)).toEqual({email:'user@example.com',password:'test password',remember_me:true});
});
test('me distinguishes expired session from backend failure', async()=>{
  global.fetch=vi.fn().mockResolvedValueOnce(reply(401)).mockResolvedValueOnce(reply(503));
  await expect(authApi.me()).resolves.toBeNull();
  await expect(authApi.me()).rejects.toMatchObject({status:503});
});
test('setup and logout support 204 and never put code in URL', async()=>{
  global.fetch=vi.fn().mockResolvedValue(reply(204));
  await expect(authApi.completeSetup('synthetic-code','test password')).resolves.toBeNull();
  expect(global.fetch.mock.calls[0][0]).toBe('/api/auth/complete-setup');
  expect(JSON.parse(global.fetch.mock.calls[0][1].body)).toEqual({setup_token:'synthetic-code',new_password:'test password'});
  await expect(authApi.logout()).resolves.toBeNull();
  expect(global.fetch.mock.calls[1][1].method).toBe('POST');
});
test('invalid profile and transport failures cannot become an authenticated session', async()=>{
  global.fetch=vi.fn().mockResolvedValueOnce(reply(200,{id:'x'})).mockRejectedValueOnce(Error('network error'));
  await expect(authApi.me()).rejects.toMatchObject({status:0});
  await expect(authApi.me()).rejects.toMatchObject({status:0});
});
