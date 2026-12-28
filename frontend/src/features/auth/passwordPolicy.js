// Mirrors backend/services/auth/passwords.py. Backend remains authoritative.
export const MIN_PASSWORD_LENGTH = 6;
export const MAX_PASSWORD_BYTES = 1024;
export const PASSWORD_HINT = 'Najmanje 6 znakova, uključujući barem jedan poseban znak (npr. !, @, #).';

export function newPasswordError(password) {
  if (typeof password !== 'string' || Array.from(password).length < MIN_PASSWORD_LENGTH) return PASSWORD_HINT;
  // Reject unpaired UTF-16 surrogates (invalid UTF-8 in the backend).
  if (Array.from(password).some(char => char.length === 1 && char.charCodeAt(0) >= 0xd800 && char.charCodeAt(0) <= 0xdfff)) return 'Lozinka sadrži nevažeći znak.';
  if (new TextEncoder().encode(password).length > MAX_PASSWORD_BYTES) return 'Lozinka je preduga.';
  // ASCII punctuation, identical to Python string.punctuation.
  if (!Array.from(password).some(char => {
    const n = char.charCodeAt(0);
    return (n >= 33 && n <= 47) || (n >= 58 && n <= 64) || (n >= 91 && n <= 96) || (n >= 123 && n <= 126);
  })) return PASSWORD_HINT;
  return '';
}
