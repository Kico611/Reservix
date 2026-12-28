import {sourceLabel,statusLabel,timeLabel} from './calendarDates';
import styles from './AppointmentList.module.css';

export default function AppointmentList({appointments,timezone,onChoose}) {
  const date=new Intl.DateTimeFormat('hr-HR',{timeZone:timezone,weekday:'short',day:'numeric',month:'numeric'});
  return <section className={styles.panel} aria-label="Popis rezervacija">
    <div className={styles.header}><h3 className={styles.title}>Popis rezervacija</h3><span className={styles.muted}>{appointments.length} rezervacija u odabranom tjednu</span></div>
    {!appointments.length?<p className={styles.muted}>Nema rezervacija za odabrane filtre.</p>:<>
      <div className={styles.columns} aria-hidden="true"><span>Datum i vrijeme</span><span>Klijent i usluga</span><span>Zaposlenik</span><span>Status</span><span/></div>
      <ul className={styles.list}>{appointments.map(a=><li key={a.id} className={styles.entry}>
        <button type="button" className={`${styles.row} ${styles[a.status]||''}`} onClick={()=>onChoose(a.id)}>
          <span className={styles.cell}><strong>{date.format(new Date(a.starts_at))}</strong><span className={styles.muted}>{timeLabel(a.starts_at,timezone)} – {timeLabel(a.ends_at,timezone)}</span></span>
          <span className={styles.cell}><strong>{a.customer_name||'Klijent bez imena'}</strong><span className={styles.muted}>{a.service_name}</span></span>
          <span className={styles.worker}>{a.employee_name}</span>
          <span className={styles.cell}><span className={styles.state}>{statusLabel[a.status]}</span><span className={styles.muted}>{sourceLabel[a.source]}</span></span>
          <span className={styles.arrow} aria-hidden="true">›</span>
        </button>
      </li>)}</ul>
    </>}
  </section>;
}
