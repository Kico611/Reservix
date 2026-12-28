import {vi} from 'vitest';
import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {LoginPage,SetupPage} from './AuthPage';
import {authApi} from './authApi';

vi.mock('./authApi',()=>({authApi:{login:vi.fn(),completeSetup:vi.fn()}}));
beforeEach(()=>vi.clearAllMocks());
function show(page){return render(<MemoryRouter>{page}</MemoryRouter>);}

test('login autofill fields and remember choice are correctly submitted',async()=>{
  const profile={id:'x',is_super_admin:false,memberships:[]};
  const onLogin=vi.fn(); authApi.login.mockResolvedValue(profile);
  show(<LoginPage onLogin={onLogin}/>);
  const email=screen.getByLabelText('E-mail adresa');
  const password=screen.getByLabelText('Lozinka');
  expect(email.getAttribute('autocomplete')).toBe('username');
  expect(password.getAttribute('autocomplete')).toBe('current-password');
  fireEvent.change(email,{target:{value:'user@example.com'}});
  fireEvent.change(password,{target:{value:'test password'}});
  fireEvent.click(screen.getByLabelText('Ostani prijavljen'));
  fireEvent.click(screen.getByRole('button',{name:'Prikaži lozinku'}));
  expect(password.type).toBe('text');
  fireEvent.submit(email.closest('form'));
  await waitFor(()=>expect(onLogin).toHaveBeenCalledWith(profile));
  expect(authApi.login).toHaveBeenCalledWith('user@example.com','test password',true);
});
test('setup rejects mismatched passwords without a network request',()=>{
  show(<SetupPage onComplete={vi.fn()}/>);
  const code=screen.getByLabelText('Jednokratni kod');
  fireEvent.change(code,{target:{value:'test-code'}});
  fireEvent.change(screen.getByLabelText('Nova lozinka'),{target:{value:'a long password 123'}});
  fireEvent.change(screen.getByLabelText('Potvrdite lozinku'),{target:{value:'another long password 456'}});
  fireEvent.submit(code.closest('form'));
  expect(screen.getByRole('alert').textContent).toContain('ne podudaraju');
  expect(authApi.completeSetup).not.toHaveBeenCalled();
});


test('setup accepts six characters with punctuation', async () => {
  authApi.completeSetup.mockResolvedValue(null);
  const onComplete = vi.fn();
  show(<SetupPage onComplete={onComplete}/>);
  const code = screen.getByLabelText('Jednokratni kod');
  fireEvent.change(code, {target:{value:'synthetic-code'}});
  fireEvent.change(screen.getByLabelText('Nova lozinka'), {target:{value:'abcde!'}});
  fireEvent.change(screen.getByLabelText('Potvrdite lozinku'), {target:{value:'abcde!'}});
  fireEvent.submit(code.closest('form'));
  await waitFor(() => expect(onComplete).toHaveBeenCalled());
  expect(authApi.completeSetup).toHaveBeenCalledWith('synthetic-code','abcde!');
});
test('setup rejects six letters without punctuation', () => {
  show(<SetupPage onComplete={vi.fn()}/>);
  const code = screen.getByLabelText('Jednokratni kod');
  fireEvent.change(code, {target:{value:'synthetic-code'}});
  fireEvent.change(screen.getByLabelText('Nova lozinka'), {target:{value:'abcdef'}});
  fireEvent.change(screen.getByLabelText('Potvrdite lozinku'), {target:{value:'abcdef'}});
  fireEvent.submit(code.closest('form'));
  expect(screen.getByRole('alert').textContent).toContain('poseban znak');
  expect(authApi.completeSetup).not.toHaveBeenCalled();
});
