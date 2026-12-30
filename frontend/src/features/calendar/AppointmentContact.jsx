import styles from './CalendarPage.module.css';

export default function AppointmentContact({appointment,manage}) {
  if(!manage || appointment.source!=='whatsapp') return null;
  const phone=appointment.customer_phone;
  const valid=typeof phone==='string' && /^\+[1-9][0-9]{1,14}$/.test(phone);
  return <section className={styles.contact} aria-label="Kontakt klijenta">
    <span className={styles.muted}>WhatsApp broj klijenta</span>
    {valid?<>
      <strong className={styles.contactNumber}>{phone}</strong>
      <a className={styles.contactLink} href={`https://wa.me/${phone.slice(1)}`} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Pošalji WhatsApp poruku <span aria-hidden="true">↗</span></a>
      <p className={styles.muted}>Otvara razgovor u WhatsAppu. Poruku šaljete sami.</p>
    </>:<p className={styles.muted}>Broj telefona nije dostupan.</p>}
  </section>;
}
