// No credentials or tokens are persisted by JavaScript. Browser owns HttpOnly cookie.
export class AuthError extends Error {
  constructor(status, message) { super(message); this.name = 'AuthError'; this.status = status; }
}

export function apiBase() {
  // Same-origin API: Vite proxy locally, reverse proxy in production.
  return '';
}

const messages = {
  400: 'Provjerite unesene podatke. Kod može biti nevažeći ili istekao.',
  401: 'E-mail ili lozinka nisu ispravni ili je sesija istekla.',
  403: 'Pristup nije dopušten. Provjerite konfiguraciju aplikacije.',
  429: 'Previše pokušaja. Pokušajte ponovno za kratko vrijeme.',
  503: 'Sustav je privremeno nedostupan. Pokušajte ponovno.',
};

async function request(path, {body, signal, method = 'GET'} = {}) {
  let response;
  try {
    response = await fetch(`${apiBase()}/api/auth${path}`, {
      method, signal, credentials: 'include', cache: 'no-store', redirect: 'error',
      headers: body === undefined ? {Accept: 'application/json'} : {
        Accept: 'application/json', 'Content-Type': 'application/json',
      },
      ...(body === undefined ? {} : {body: JSON.stringify(body)}),
    });
  } catch (error) {
    if (error.name === 'AbortError' || error instanceof AuthError) throw error;
    throw new AuthError(0, 'Nije moguće povezati se sa sustavom. Provjerite vezu i pokušajte ponovno.');
  }
  if (!response.ok) throw new AuthError(response.status, messages[response.status] || 'Došlo je do pogreške. Pokušajte ponovno.');
  if (response.status === 204) return null;
  try {
    const user = await response.json();
    if (!user || typeof user.id !== 'string' || typeof user.is_super_admin !== 'boolean' || !Array.isArray(user.memberships)) throw Error();
    return user;
  } catch { throw new AuthError(0, 'Sustav je vratio neočekivani odgovor.'); }
}

export const authApi = {
  async me(signal) {
    try { return await request('/me', {signal}); }
    catch (error) { if (error.status === 401) return null; throw error; }
  },
  login: (email, password, rememberMe) => request('/login', {method:'POST', body:{email, password, remember_me:rememberMe}}),
  logout: () => request('/logout', {method:'POST'}),
  changePassword: (currentPassword,newPassword) => request('/change-password',{method:'POST',body:{current_password:currentPassword,new_password:newPassword}}),
  logoutAll: () => request('/logout-all',{method:'POST'}),
  completeSetup: (setupToken, newPassword) => request('/complete-setup', {method:'POST', body:{setup_token:setupToken, new_password:newPassword}}),
};
