import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {act, cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import PwaControls from './PwaControls';
let online;
const original = Object.getOwnPropertyDescriptor(navigator,'onLine');
beforeEach(() => {online=true; Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>online});});
afterEach(() => {cleanup(); if(original)Object.defineProperty(navigator,'onLine',original);else delete navigator.onLine;});
it('does not display installation UI in dev mode', () => {
  render(<PwaControls enabled={false}/>); expect(screen.queryByLabelText('Reservix aplikacija')).toBeNull();
});
it('shows manual instructions when there is no native install event', () => {
  render(<PwaControls enabled/>); fireEvent.click(screen.getByRole('button',{name:'Kako instalirati?'}));
  expect(screen.getByText(/izbornik preglednika|Dodaj na početni zaslon/)).toBeTruthy();
});
it('calls the native install prompt only after a user click', async () => {
  render(<PwaControls enabled/>);
  const event = new Event('beforeinstallprompt',{cancelable:true});
  event.prompt = vi.fn().mockResolvedValue(undefined);
  event.userChoice = Promise.resolve({outcome:'accepted'});
  act(()=>window.dispatchEvent(event));
  expect(event.defaultPrevented).toBe(true);
  expect(event.prompt).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Instaliraj Reservix'}));
  await waitFor(()=>expect(event.prompt).toHaveBeenCalledTimes(1));
  await waitFor(()=>expect(screen.queryByRole('button',{name:'Instaliraj Reservix'})).toBeNull());
});
it('reports offline state and removes the warning when the connection returns', () => {
  render(<PwaControls enabled/>);
  online=false; act(()=>window.dispatchEvent(new Event('offline')));
  expect(screen.getByRole('status').textContent).toMatch(/Nema internetske veze/);
  expect(screen.queryByRole('button',{name:'Kako instalirati?'})).toBeNull();
  online=true; act(()=>window.dispatchEvent(new Event('online')));
  expect(screen.queryByRole('status')).toBeNull();
});
