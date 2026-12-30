import {afterEach,expect,it} from 'vitest';
import {cleanup,render,screen} from '@testing-library/react';
import AppointmentContact from './AppointmentContact';
afterEach(cleanup);
const appointment={source:'whatsapp',customer_phone:'+38763123456',status:'cancelled'};
it('shows the contact even after cancellation, opening a manual WhatsApp chat',()=>{
  render(<AppointmentContact appointment={appointment} manage/>);
  expect(screen.getByText('+38763123456')).toBeTruthy();
  const link=screen.getByRole('link',{name:/Pošalji WhatsApp poruku/});
  expect(link.getAttribute('href')).toBe('https://wa.me/38763123456');
  expect(link.getAttribute('rel')).toBe('noopener noreferrer');
});
it('does not display employee contacts or manual bookings',()=>{
  const {rerender}=render(<AppointmentContact appointment={appointment} manage={false}/>);
  expect(screen.queryByRole('link')).toBeNull();
  expect(screen.queryByText(appointment.customer_phone)).toBeNull();
  rerender(<AppointmentContact appointment={{...appointment,source:'admin'}} manage/>);
  expect(screen.queryByRole('link')).toBeNull();
});
it('never turns missing or non-phone identifiers into a WhatsApp link',()=>{
  const {rerender}=render(<AppointmentContact appointment={{...appointment,customer_phone:null}} manage/>);
  expect(screen.getByText('Broj telefona nije dostupan.')).toBeTruthy();
  expect(screen.queryByRole('link')).toBeNull();
  rerender(<AppointmentContact appointment={{...appointment,customer_phone:'12345@lid'}} manage/>);
  expect(screen.queryByRole('link')).toBeNull();
});
