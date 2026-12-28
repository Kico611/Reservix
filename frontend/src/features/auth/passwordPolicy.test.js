import {describe, expect, test} from 'vitest';
import {newPasswordError} from './passwordPolicy';

describe('new password policy', () => {
  test.each(['abcde!', '12345@', 'čćžšđ#', '😀😀😀😀😀!'])('accepts six characters including punctuation: %s', password => {
    expect(newPasswordError(password)).toBe('');
  });
  test.each(['abc!', 'abcd!', 'abcdef', '123456', 'abcde ', '😀😀😀😀!', 'x'.repeat(1024)+'!', '\ud800abcde!'])('rejects invalid password', password => {
    expect(newPasswordError(password)).not.toBe('');
  });
});
