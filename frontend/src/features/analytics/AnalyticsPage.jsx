import {useEffect,useState} from 'react';
import {Link} from 'react-router-dom';
import {useWorkspace} from '../workspace/WorkspaceContext';
import {analyticsRequest} from './analyticsApi';
import styles from './AnalyticsPage.module.css';
const periods=[['week','Ovaj tjedan'],['month','Ovaj mjesec'],['last_month','Prošli mjesec'],['custom','Odaberi datume']];
const number=n=>Number(n).toLocaleString('hr-HR');
const hours=n=>`${number(Math.floor(n/60))} h ${n%60?`${n%60} min`:''}`.trim();
const dateLabel=d=>d?d.split('-').reverse().join('.')+'.':'—';
const money=(rows,currency)=>rows.length?rows.map(x=>`${Number(x.amount).toLocaleString('hr-HR',{minimumFractionDigits:2,maximumFractionDigits:2})} ${x.currency==='BAM'?'KM':x.currency}`).join(' + '):`0,00 ${currency==='BAM'?'KM':currency}`;
const ratio=(n,total)=>total?`${Math.round(n/total*100)} %`:'—';
function Breakdown({title,rows,currency}){return <section className={styles.panel}><h2>{title}</h2>{!rows.length?<p className={styles.muted}>Nema rezervacija u odabranom razdoblju.</p>:<div className={styles.scroll}><table><thead><tr><th>Naziv</th><th>Rezervacije</th><th>Završene</th><th>Otkazane</th><th>Nedolasci</th><th>Vrijednost završenih</th></tr></thead><tbody>{rows.map(r=><tr key={r.id}><th scope="row">{r.name}</th><td>{number(r.total)}</td><td>{number(r.completed)}</td><td>{number(r.cancelled)}</td><td>{number(r.no_show)}</td><td>{money(r.values,currency)}</td></tr>)}</tbody></table></div>}</section>}
export default function AnalyticsPage(){
  const {workspace,onLogout,refresh}=useWorkspace();
  const [period,setPeriod]=useState('month'),[query,setQuery]=useState({period:'month'}),[first,setFirst]=useState(''),[last,setLast]=useState('');
  const [data,setData]=useState(null),[error,setError]=useState(''),[status,setStatus]=useState(0),[loading,setLoading]=useState(true),[retry,setRetry]=useState(0);
  useEffect(()=>{const ctrl=new AbortController();setLoading(true);setError('');setData(null);
    analyticsRequest(workspace,query,ctrl.signal).then(result=>{if(ctrl.signal.aborted)return;setData(result);setFirst(v=>v||result.first);setLast(v=>v||result.last);setLoading(false);}).catch(e=>{if(ctrl.signal.aborted)return;if(e.status===401)onLogout();setStatus(e.status);setError(e.message||'Statistika nije dostupna.');setLoading(false);});return ()=>ctrl.abort();
  },[workspace,query,retry,onLogout]);
  function changePeriod(p){setPeriod(p);if(p!=='custom'){setQuery({period:p});}else if(data){setFirst(data.first);setLast(data.last);}}
  function apply(e){e.preventDefault();if(first&&last&&first<=last)setQuery({period:'custom',first,last});}
  const max=Math.max(1,...(data?.series||[]).map(x=>x.total));
  return <div className={styles.page}>
    <section className={styles.panel}><h2>Razdoblje</h2><div className={styles.periods}>{periods.map(([id,label])=><button type="button" key={id} aria-pressed={period===id} className={period===id?styles.selected:styles.button} onClick={()=>changePeriod(id)}>{label}</button>)}</div>
    {period==='custom'&&<form className={styles.form} onSubmit={apply}><label>Od<input type="date" required value={first} onChange={e=>setFirst(e.target.value)}/></label><label>Do<input type="date" required min={first||undefined} value={last} onChange={e=>setLast(e.target.value)}/></label><button type="submit" className={styles.selected}>Prikaži</button></form>}
    {data&&<p className={styles.muted}>Prikazano: {dateLabel(data.first)} – {dateLabel(data.last)} · prema datumu termina</p>}</section>
    {loading&&<p role="status" className={styles.panel}>Učitavanje statistike…</p>}
    {error&&<section role="alert" className={styles.panel}><p>{error}</p><button className={styles.button} onClick={status===403?refresh:()=>setRetry(x=>x+1)}>Pokušaj ponovno</button></section>}
    {data&&<><div className={styles.cards}>{[['Vrijednost završenih usluga',money(data.completed_values,data.currency),data.unpriced_completed?`${data.unpriced_completed} završenih bez cijene`:'Nije evidencija naplate'],['Rezervacije',number(data.total),`${number(data.unique_customers)} različitih klijenata`],['Završene rezervacije',number(data.counts.completed),hours(data.completed_minutes)],['Rezervirano vrijeme',hours(data.booked_minutes),'Potvrđene i završene rezervacije']].map(([label,value,description])=><section key={label} className={styles.metric}><p>{label}</p><strong>{value}</strong><small>{description}</small></section>)}</div>
    <section className={styles.panel}><h2>Status rezervacija</h2><div className={styles.statuses}>{[['confirmed','Potvrđene'],['completed','Završene'],['cancelled','Otkazane'],['no_show','Nedolasci']].map(([id,label])=><div key={id}><span>{label}</span><strong>{number(data.counts[id])}</strong><small>{ratio(data.counts[id],data.total)}</small></div>)}</div></section>
    <section className={styles.panel}><h2>Rezervacije po {data.series_unit==='month'?'mjesecima':'danima'}</h2>{data.total===0?<p className={styles.muted}>Nema rezervacija u odabranom razdoblju.</p>:<><p className={styles.muted}>Ukupno rezervacija · zeleno označava završene</p><div className={styles.graph} role="list" aria-label="Rezervacije po razdoblju">{data.series.map(r=><div key={r.date} role="listitem" className={styles.barItem}><span>{r.date.slice(0,7)===r.date?r.date:r.date.slice(8)+'.'+r.date.slice(5,7)+'.'}</span><div className={styles.track}><div className={styles.bar} style={{width:`${r.total/max*100}%`}}><div className={styles.done} style={{width:`${r.total?r.completed/r.total*100:0}%`}}/></div></div><span aria-label={`${r.completed} završeno od ${r.total}`}>{r.completed}/{r.total}</span></div>)}</div></>}</section>
    <section className={styles.panel}><h2>Izvor rezervacija</h2><div className={styles.statuses}>{[['whatsapp','WhatsApp'],['admin','Ručno'],['import','Uvezene']].map(([id,label])=><div key={id}><span>{label}</span><strong>{number(data.sources[id])}</strong><small>{ratio(data.sources[id],data.total)}</small></div>)}</div></section>
    <Breakdown title="Usluge" rows={data.services} currency={data.currency}/><Breakdown title="Zaposlenici" rows={data.employees} currency={data.currency}/>
    <section className={styles.panel}><h2>Popunjenost rasporeda</h2><p className={styles.muted}>Dnevnu popunjenost pogledajte na Pregledu. Povijesni postotak nije prikazan jer se standardno radno vrijeme može naknadno mijenjati. Rezervirani sati iznad izračunati su iz stvarnih termina.</p><Link className={styles.link} to="/dashboard">Otvori dnevni pregled</Link></section></>}
  </div>;
}
