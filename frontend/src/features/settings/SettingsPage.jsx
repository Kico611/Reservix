import {useEffect,useRef,useState} from 'react';
import {useWorkspace} from '../workspace/WorkspaceContext';
import {settingsRequest} from './settingsApi';
import styles from './Settings.module.css';
const options=[[60,'1 sat'],[120,'2 sata'],[180,'3 sata'],[360,'6 sati'],[720,'12 sati'],[1440,'24 sata'],[2880,'48 sati'],[10080,'7 dana']];
export default function SettingsPage(){
  const {workspace,onLogout}=useWorkspace();
  const [data,setData]=useState(null),[draft,setDraft]=useState(null),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[retry,setRetry]=useState(0);
  const lock=useRef(false),live=useRef(false);
  useEffect(()=>{live.current=true;const c=new AbortController();setData(null);setDraft(null);setError('');settingsRequest(workspace,{signal:c.signal}).then(r=>{if(!c.signal.aborted){setData(r);setDraft(r);}}).catch(e=>{if(!c.signal.aborted){if(e.status===401)onLogout();else setError(e.message);}});return()=>{live.current=false;c.abort();};},[workspace.tenant_id,workspace.salon_id,retry,onLogout]);
  const change=(key,value)=>{if(!lock.current)setDraft(old=>({...old,[key]:value}));};
  async function save(e){e.preventDefault();if(lock.current)return;lock.current=true;setBusy(true);setError('');setNotice('');try{const r=await settingsRequest(workspace,{body:{name:draft.name, currency: draft.currency,city:draft.city,address:draft.address||null,reminder_enabled:draft.reminder_enabled?'yes':'no',lead_minutes:String(draft.lead_minutes),version:data.version}});if(live.current){setData(r);setDraft(r);setNotice('Postavke su spremljene. Naziv u navigaciji osvježit će se pri sljedećem učitavanju.');}}catch(e){if(live.current){if(e.status===401)onLogout();else setError(e.message);}}finally{lock.current=false;if(live.current)setBusy(false);}}
  if(!draft)return <section className={styles.panel}>{error?<><p role="alert">{error}</p><button onClick={()=>setRetry(n=>n+1)}>Pokušaj ponovno</button></>:<p role="status">Učitavanje postavki…</p>}</section>;
  const choices=options.some(([n])=>n===Number(draft.lead_minutes))?options:[...options,[Number(draft.lead_minutes),`${draft.lead_minutes} min (trenutno)`]].sort((a,b)=>a[0]-b[0]);
  return <form className={styles.page} onSubmit={save}><section className={styles.panel}><h2>Podaci salona</h2><div className={styles.fields}><label>Naziv salona<input required maxLength={150} value={draft.name} onChange={e=>change('name',e.target.value)}/></label><label>Grad<input required maxLength={100} value={draft.city} onChange={e=>change('city',e.target.value)}/></label><label>Adresa (neobavezno)<input maxLength={255} value={draft.address||''} onChange={e=>change('address',e.target.value)}/></label></div><label>Valuta salona
      <select value={draft.currency} disabled={busy} onChange={e => change("currency", e.target.value)}>
        <option value="BAM">KM (BAM)</option><option value="EUR">Euro (EUR)</option>
        {!["BAM", "EUR"].includes(data.currency) && <option value={data.currency}>{data.currency}</option>}
      </select>
    </label>
    <p className={styles.muted}>Valuta vrijedi za sve usluge salona. Za promjenu prvo uklonite postojeće cijene (uključujući posebne cijene) i riješite buduće ili tekuće potvrđene termine. Stare rezervacije zadržavaju svoju valutu.</p>
    <p className={styles.muted}>Vremenska zona: {data.timezone} · Država: {data.country}</p></section>
  <section className={styles.panel}><h2>Podsjetnici na rezervacije</h2><label className={styles.check}><input type="checkbox" checked={draft.reminder_enabled} onChange={e=>change('reminder_enabled',e.target.checked)}/> Šalji WhatsApp podsjetnike</label><p className={styles.muted}>Za potvrđene WhatsApp rezervacije s dostupnim primateljem, samo na aktivnom zasebnom (Pro) WhatsApp broju. Na zajedničkom broju podsjetnici se ne šalju. Slanje mora biti uključeno i na poslužitelju.</p>{draft.reminder_enabled&&<label>Pošalji prije termina<select value={draft.lead_minutes} onChange={e=>change('lead_minutes',Number(e.target.value))}>{choices.map(([n,label])=><option key={n} value={n}>{label}</option>)}</select></label>}<p className={styles.muted}>Već poslane poruke ne mogu se povući. Sustav neće ponovno slati već evidentirane podsjetnike.</p></section>
  {error&&<p role="alert" className={styles.error}>{error} <button type="button" disabled={busy} onClick={()=>setRetry(n=>n+1)}>Ponovno učitaj</button></p>}{notice&&<p role="status" className={styles.notice}>{notice}</p>}<div className={styles.actions}><button className={styles.primary} disabled={busy||JSON.stringify(data)===JSON.stringify(draft)}>{busy?'Spremanje…':'Spremi promjene'}</button></div></form>;
}
