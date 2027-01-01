import {useEffect, useRef, useState} from 'react';
import {Link} from 'react-router-dom';
import AdminIcon from '../../layouts/AdminIcon';
import {useWorkspace} from '../workspace/WorkspaceContext';
import styles from './PlatformDashboardPage.module.css';

const fmt = value => new Intl.NumberFormat('hr-HR').format(value);
const stamp = value => value ? new Date(value).toLocaleString('hr-HR', {timeZone:'Europe/Sarajevo',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}) : 'Nema podataka';
const dateLabel = value => new Date(`${value}T12:00:00Z`).toLocaleDateString('hr-HR', {timeZone:'Europe/Sarajevo',weekday:'short',day:'numeric',month:'numeric'});
const kinds = {salon:'Salon',tenant:'Poslovni subjekt',channel:'WhatsApp kanal',account:'Račun',user:'Račun'};
const actions = {created:'Kreirano',updated:'Ažurirano',activated:'Aktivirano',deactivated:'Deaktivirano',deleted:'Obrisano',linked:'Povezano',status_active:'Aktivirano',status_inactive:'Deaktivirano',status_suspended:'Suspendirano',draft_created:'Nacrt kreiran',draft_updated:'Nacrt uređen',draft_deleted:'Nacrt obrisan',account_created:'Račun kreiran',reset_issued:'Kod izdan',salon_linked:'Salon povezan'};

function Metric({icon,label,value,detail,to}) {
  return <Link className={styles.metric} to={to}>
    <span className={styles.metricTop}><span>{label}</span><span className={styles.icon}><AdminIcon name={icon}/></span></span>
    <strong className={styles.value}>{fmt(value)}</strong><span className={styles.muted}>{detail}</span>
  </Link>;
}
function StatusRow({label,value,detail,tone='neutral'}) {
  return <div className={styles.statusRow}><div><strong>{label}</strong><small>{detail}</small></div><span className={`${styles.state} ${styles[tone]}`}>{value}</span></div>;
}
function Timeline({days}) {
  const max=Math.max(1,...days.map(d=>d.count));
  return <section className={styles.panel}>
    <header className={styles.sectionHead}><div><h2>Termini u posljednjih 7 dana</h2><p>Prema datumu termina, bez otkazanih rezervacija.</p></div><strong>{fmt(days.reduce((n,d)=>n+d.count,0))}</strong></header>
    <div className={styles.chart} role="list" aria-label="Broj termina po danima">
      {days.map((d,i)=><div key={d.date} role="listitem" aria-label={`${dateLabel(d.date)}: ${d.count} termina`} className={styles.barColumn}>
        <div className={styles.barTrack}><div className={`${styles.bar} ${i===days.length-1?styles.today:''}`} style={{height:`${d.count?Math.max(3,d.count/max*100):0}%`}}/><span className={styles.barValue}>{fmt(d.count)}</span></div>
        <small>{dateLabel(d.date)}</small>
      </div>)}
    </div>
  </section>;
}
function DashboardContent({data,stale}) {
  const {salons:s,accounts:a,channels:c,appointments:p,health:h,workers:w,alerts:l,outbox:o}=data;
  const totalChannels=c.active+c.inactive+c.suspended;
  const healthTone=h.unhealthy?'bad':h.unverified?'warn':c.active?'good':'neutral';
  const workerTone=w.attention?'bad':w.unverified?'warn':c.active?'good':'neutral';
  return <>
    <div className={styles.metrics}>
      <Metric icon="building" label="Aktivni saloni" value={s.active} detail={`${s.basic} Basic · ${s.pro} Pro${s.mixed?` · ${s.mixed} višestruko`:''} · ${s.without_active_channel} bez aktivnog kanala`} to="/superadmin/tenants"/>
      <Metric icon="channel" label="WhatsApp kanali" value={totalChannels} detail={`${c.active} aktivnih · ${c.inactive} neaktivnih · ${c.suspended} suspendiranih`} to="/superadmin/channels"/>
      <Metric icon="users" label="Aktivni računi" value={a.active} detail={`${a.owners} vlasnika · ${a.employees} zaposlenika · ${a.total} ukupno`} to="/superadmin/accounts"/>
      <div className={styles.metric}><span className={styles.metricTop}><span>Termini danas</span><span className={styles.icon}><AdminIcon name="calendar"/></span></span><strong className={styles.value}>{fmt(p.today)}</strong><span className={styles.muted}>Svi saloni · bez otkazanih termina</span></div>
    </div>
    <div className={styles.columns}>
      <Timeline days={p.days}/>
      <section className={styles.panel}>
        <header className={styles.sectionHead}><div><h2>Stanje sustava</h2><p>Sažetak zadnjih dostupnih provjera.</p></div></header>
        <StatusRow label="Baza podataka" value={stale?"Nije potvrđeno":"Dostupna"} detail={stale?"Prikaz zadnjeg uspješnog pregleda":"Uspješno dohvaćeni podaci"} tone={stale?"warn":"good"}/>
        <StatusRow label="WhatsApp autorizacija" value={`${h.authorized}/${c.active}`} detail={`${h.unhealthy} neispravnih · ${h.unverified} bez svježe provjere`} tone={healthTone}/>
        <StatusRow label="Outbox workeri" value={`${w.running}/${c.active}`} detail={`${w.attention} zahtijeva provjeru · ${w.unverified} nije praćeno ili se pokreće`} tone={workerTone}/>
        <StatusRow label="Blokirani kanali" value={fmt(data.blocked_channels)} detail="Aktivne zaštitne blokade slanja" tone={data.blocked_channels?'bad':'neutral'}/>
        <StatusRow label="Operational monitoring" value={{running:'Radi',stale:'Zastario',not_running:'Nije pokrenut'}[l.monitor_status]||'Nepoznato'} detail={`Zadnji ciklus: ${stamp(l.last_monitor_at)}`} tone={l.monitor_status==='running'?'good':'warn'}/>
      </section>
    </div>
    <div className={styles.columns}>
      <section className={styles.panel}>
        <header className={styles.sectionHead}><div><h2>Poruke i upozorenja</h2><p>Trenutno stanje reda i zabilježena upozorenja.</p></div></header>
        <div className={styles.smallMetrics}>
          {[['Na čekanju',o.pending,'neutral'],['Šalju se',o.sending,'neutral'],['Neuspjele · 24 h',o.failed_24h,o.failed_24h?'bad':'neutral'],['Nepoznat ishod · 24 h',o.unknown_24h,o.unknown_24h?'warn':'neutral'],['Kritična upozorenja',l.critical,l.critical?'bad':'neutral'],['Ostala upozorenja',l.warning,l.warning?'warn':'neutral']].map(([label,value,tone])=><div className={styles.smallMetric} key={label}><small>{label}</small><strong className={styles[tone]}>{fmt(value)}</strong></div>)}
        </div>
        {l.monitor_status!=='running'&&<p className={styles.notice}>Broj zabilježenih upozorenja nije potvrda da nema novih incidenata. Monitoring nije svježe potvrđen.</p>}
        <p className={styles.muted}>Uspješan ciklus workera ne dokazuje isporuku poruke.</p>
      </section>
      <section className={styles.panel}>
        <header className={styles.sectionHead}><div><h2>Posljednje aktivnosti</h2><p>Administrativne promjene platforme.</p></div></header>
        {data.events.length===0?<p className={styles.muted}>Još nema zabilježenih aktivnosti.</p>:<div className={styles.events}>{data.events.map((e,i)=><div key={`${e.at}-${i}`} className={styles.event}><span className={styles.eventIcon}><AdminIcon name="shield"/></span><div><strong>{kinds[e.entity_type]||'Platforma'} · {actions[e.action]||'Administrativna promjena'}</strong><small>{stamp(e.at)}</small></div></div>)}</div>}
      </section>
    </div>
    <p className={styles.muted}>Basic i Pro označavaju aktivne veze s kanalima, ne naplaćene pretplate. Jedan račun može imati više uloga.</p>
  </>;
}
export default function PlatformDashboardPage(){
  const {onLogout}=useWorkspace();
  const [data,setData]=useState(null),[error,setError]=useState(''),[loading,setLoading]=useState(true);
  const reload=useRef(null);
  const logoutRef=useRef(onLogout);
  logoutRef.current=onLogout;
  useEffect(()=>{
    let alive=true, controller=null, busy=false;
    async function load(){
      if(!alive||busy)return;
      busy=true;controller=new AbortController();setLoading(true);
      try{
        const r=await fetch('/api/superadmin/dashboard',{credentials:'include',cache:'no-store',redirect:'error',signal:controller.signal,headers:{Accept:'application/json'}});
        if(!alive)return;
        if(r.status===401||r.status===403){setData(null);if(r.status===401)logoutRef.current?.();setError(r.status===401?'Sesija je istekla.':'Pristup nije dopušten.');return;}
        if(!r.ok)throw new Error('request');
        const result=await r.json();
        if(alive){setData(result);setError('');}
      }catch(e){if(alive&&e.name!=='AbortError')setError('Nije moguće dohvatiti aktualne podatke.');}
      finally{busy=false;if(alive)setLoading(false);}
    }
    const visible=()=>{if(document.visibilityState!=='hidden')void load();};
    reload.current=load;void load();
    const timer=setInterval(visible,30000);
    document.addEventListener('visibilitychange',visible);
    return ()=>{alive=false;controller?.abort();clearInterval(timer);document.removeEventListener('visibilitychange',visible);reload.current=null;};
  },[]);
  return <div className={styles.page}>
    <div className={styles.toolbar}><span className={styles.muted}>{data?`Zadnje osvježavanje: ${stamp(data.as_of)}`:'Pregled platforme'}{error&&data?' · zastarjeli podaci':''}</span><button type="button" className={styles.refresh} disabled={loading} onClick={()=>reload.current?.()}>{loading?'Učitavanje…':'Osvježi'}</button></div>
    {error&&<p className={styles.error} role="alert">{error}{data?' Prikazan je zadnji uspješni pregled.':''}</p>}
    {!data&&!error&&<p className={styles.muted} role="status">Učitavanje pregleda sustava…</p>}
    {data&&<DashboardContent data={data} stale={!!error}/>}
  </div>;
}
