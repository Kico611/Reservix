import { useEffect, useRef, useState } from "react";
import { useWorkspace } from "../workspace/WorkspaceContext";
import styles from "./AccountsPage.module.css";
import ui from "./ChannelsPage.module.css";
const base = "/api/superadmin/channels";
const labels = {
  active: "Aktivan",
  inactive: "Neaktivan",
  suspended: "Suspendiran",
};
const reasons = {draft_has_history:'Kanal više nije neiskorišteni nacrt. Povijest i veze moraju ostati sačuvane.',draft_runtime_allowed:'Kanal je na popisu dopuštenih runtime kanala. Uklonite ga iz backend konfiguracije prije brisanja.',runtime_not_allowed:'Kanal nije dopušten u aktivnom dinamičkom runtimeu. Provjerite backend konfiguraciju i ponovno učitajte popis.',unsupported_transition:'Ova promjena statusa nije dopuštena. Suspendirani kanal zahtijeva zaseban postupak.',webhook_confirmation_required:'Potvrdite da je webhook konfiguriran u Whapiju.',channel_changed:'Kanal je promijenjen. Zatvorite modal i osvježite popis.',configuration_not_verified:'Konfiguracija nije potvrđena. Provjerite token, webhook secret, ID i broj.',channel_circuit_blocked:'Kanal je blokiran sigurnosnim circuit breakerom. Aktivacija ne zaobilazi zaštitu.',upcoming_appointments:'Povezani saloni imaju potvrđene termine koji još nisu završili. Kanal nije deaktiviran.',
  check_busy: "Provjera je trenutno zauzeta. Pokušajte ponovno.",
  configuration_changed: "Konfiguracija se promijenila. Osvježite popis.",
  duplicate_provider_id: "Whapi Channel ID već postoji.",
  duplicate_phone: "WhatsApp broj već postoji.",
  draft_conflict: "Kanal nije kreiran zbog konflikta podataka.",
  scope_busy: "Trenutno se obrađuje zahtjev. Pokušajte ponovno.",
  inactive_scope: "Kanal, salon ili poslovni subjekt nije aktivan.",
  salon_already_linked:
    "Salon ima postojeću ili povijesnu vezu s kanalom. Premještanje nije dostupno u ovoj fazi.",
  dedicated_occupied: "Pro kanal već ima ili je imao dodijeljen salon.",
  channel_outbox_busy:
    "Na kanalu postoje poruke koje čekaju slanje. Pokušajte kasnije.",
  link_conflict:
    "Povezivanje nije uspjelo zbog promjene podataka. Osvježite popis.",
};
const checkNames = {
  token: "API token",
  webhook_secret: "Webhook secret (lokalni format)",
  independent_credentials: "Odvojeni token i secret",
  provider_health: "Whapi autorizacija",
  channel_identity: "Whapi Channel ID",
  phone_identity: "WhatsApp broj",
};
function checkLabel(value) {
  return (
    {
      ok: "U redu",
      missing_or_invalid: "Nedostaje ili nije ispravno",
      duplicate: "Koristi se na drugom kanalu",
      not_checked: "Nije provjereno",
      not_confirmed: "Nije potvrđeno",
      mismatch: "Ne podudara se",
      AUTH: "Autoriziran",
      QR: "Potreban QR",
      STOP: "Zaustavljen",
      INIT: "Inicijalizacija",
      LAUNCH: "Pokretanje",
      SYNC_ERROR: "Greška sinkronizacije",
      UNKNOWN: "Nepoznato",
      channel_identity_mismatch: "Pogrešan ID kanala",
      health_network_error: "Veza nije dostupna",
      invalid_response: "Neispravan odgovor providera",
      unsupported_provider: "Provider nije podržan",
    }[value] ||
    (/^health_http_[0-9]{3}$/.test(value)
      ? `Whapi HTTP ${value.slice(-3)}`
      : "Nije potvrđeno")
  );
}
async function request(path, { body, signal } = {}) {
  const r = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    signal,
    credentials: "include",
    cache: "no-store",
    redirect: "error",
    headers:
      body === undefined
        ? { Accept: "application/json" }
        : { Accept: "application/json", "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!r.ok) {
    let detail;
    try {
      detail = (await r.json()).detail;
    } catch {}
    throw Object.assign(
      new Error(
        reasons[detail] ||
          {
            401: "Sesija je istekla.",
            403: "Pristup nije dopušten.",
            404: "Kanal ili salon više nije dostupan.",
            409: "Podaci su promijenjeni. Osvježite popis.",
          }[r.status] ||
          "Zahtjev nije uspio.",
      ),
      { status: r.status },
    );
  }
  return r.json();
}
const runtimeLabels = {
  waiting: "Čeka provjeru",
  starting: "Pokretanje",
  running: "Radi",
  stopping: "Zaustavljanje",
  stopped: "Zaustavljen",
  inactive: "Kanal nije aktivan",
  not_found: "Kanal nije pronađen",
  invalid_configuration: "Neispravna konfiguracija",
  discovery_error: "Greška dohvaćanja",
  worker_error: "Greška workera",
};
function RuntimeStatus({ runtime }) {
  const status = runtime?.status;
  const last = runtime?.last_tick_at;
  const schedulers=runtime?.schedulers;
  const tone =
    status === "running"
      ? ui.good
      : ["worker_error", "discovery_error", "invalid_configuration"].includes(
            status,
          )
        ? ui.bad
        : ui.neutral;
  return (
    <div className={ui.runtime}>
      <div className={ui.sectionHeading}>
        <strong>Outbox worker</strong>
        <span className={`${ui.state} ${tone}`}>
          {runtimeLabels[status] || "Nije praćen"}
        </span>
      </div>
      <p>
        {last
          ? `Zadnji završeni ciklus: ${new Date(last).toLocaleString("hr-HR")}`
          : "Nema potvrđenog ciklusa u ovom supervisoru."}
      </p>
      <p>
        {status
          ? "Ciklus ne potvrđuje isporuku poruke."
          : 'Prikaz statusa dostupan je samo u dinamičkom načinu rada za dopuštene kanale.'}</p>{schedulers&&<div className={ui.schedulerRows}>{[['health','Health'],['reminders','Podsjetnici'],['reconciliation','Provjera isporuke']].map(([key,name])=>{const job=schedulers[key];const state=job?.status;const label=state==='not_applicable'?'Samo Pro':state==='waiting_salon'?'Čeka aktivan salon':runtimeLabels[state]||'Isključen';return <div key={key} className={ui.schedulerRow}><div><strong>{name}</strong>{job?.last_tick_at&&<small>Zadnji ciklus: {new Date(job.last_tick_at).toLocaleString('hr-HR')}</small>}</div><span className={`${ui.state} ${state==='running'?ui.good:['worker_error','discovery_error','invalid_configuration'].includes(state)?ui.bad:ui.neutral}`}>{label}</span></div>;})}</div>}</div>
  );
}
function Diagnostics({ result }) {
  const count = Object.keys(checkNames).filter(
    (key) => result.checks?.[key] === "ok",
  ).length;
  return (
    <div className={ui.diagnostic} role="status">
      <div
        className={`${ui.checkHeader} ${result.configuration_verified ? ui.good : ui.warn}`}
      >
        <strong>
          {result.configuration_verified
            ? "Konfiguracija potvrđena"
            : "Konfiguracija nije potpuno potvrđena"}
        </strong>
        <span>{count}/6 provjera</span>
      </div>
      <div className={ui.progress} aria-hidden="true">
        <span style={{ width: `${(count / 6) * 100}%` }} />
      </div>
      {[
        [
          "Lokalna konfiguracija",
          ["token", "webhook_secret", "independent_credentials"],
        ],
        [
          "Whapi veza i identitet",
          ["provider_health", "channel_identity", "phone_identity"],
        ],
      ].map(([title, keys]) => (
        <div className={ui.checkGroup} key={title}>
          <h4>{title}</h4>
          {keys.map((key) => {
            const v = result.checks?.[key] || "not_checked";
            return (
              <div key={key} className={ui.checkRow}>
                <span>{checkNames[key]}</span>
                <span
                  className={`${ui.result} ${v === "ok" ? ui.good : ["not_checked", "not_confirmed"].includes(v) ? ui.neutral : ui.warn}`}
                >
                  {v === "ok" ? "✓ " : ""}
                  {checkLabel(v)}
                </span>
              </div>
            );
          })}
        </div>
      ))}
      <p className={ui.note}>
        Provjera je trenutna snimka konfiguracije. Webhook isporuka nije
        provjerena; aktivnost workera prikazuje se zasebno. Status kanala nije
        promijenjen.
      </p>
    </div>
  );
}
function SetupDetails({ setup }) {
  return (
    <details className={ui.setup}>
      <summary>Konfiguracija za kasniju aktivaciju</summary>
      <div className={ui.setupBody}>
        {[
          ["Webhook putanja", setup.webhook_path],
          ["Backend varijabla za token", setup.token_env],
          ["Backend varijabla za webhook secret", setup.webhook_secret_env],
        ].map(([label, value]) => (
          <div key={label}>
            <span>{label}</span>
            <code>{value}</code>
          </div>
        ))}
        <p>Prikazani su samo nazivi varijabli, ne njihove vrijednosti.</p>
      </div>
    </details>
  );
}
export default function ChannelsPage() {
  const { onLogout } = useWorkspace();
  const [data, setData] = useState(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [revision, setRevision] = useState(0);
  const [query, setQuery] = useState(""),
    [type, setType] = useState("all"),
    [status, setStatus] = useState("all");
  const [editor, setEditor] = useState(null),
    [salon, setSalon] = useState(""),
    [busy, setBusy] = useState(false),
    [formError, setFormError] = useState("");
  const [draft, setDraft] = useState({
    name: "",
    phone_number: "",
    provider_channel_id: "",
    channel_type: "shared",
  });
  const [checks, setChecks] = useState({}),
    [checkErrors, setCheckErrors] = useState({}),
    [checking, setChecking] = useState("");
  const [webhookConfirmed,setWebhookConfirmed]=useState(false);
  const checkLock = useRef(false);
  const lock = useRef(false),
    dialog = useRef(null),
    focus = useRef(null),
    mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  // Phase 4D: serial polling, abort on manual refresh or route change; no loading flicker.
  useEffect(()=>{
    const c=new AbortController();let timer;let initial=true;
    setLoading(true);setError('');
    const schedule=()=>{if(!c.signal.aborted)timer=setTimeout(load,5000);};
    async function load(){
      if(c.signal.aborted)return;
      if(!initial&&(document.visibilityState==='hidden'||lock.current||checkLock.current)){schedule();return;}
      try{
        const v=await request(base,{signal:c.signal});
        if(c.signal.aborted)return;
        setData(v);setError('');
      }catch(e){
        if(c.signal.aborted)return;
        if(e.status===401){c.abort();onLogout();return;}
        if(initial){setData(null);setError(e.message);}
        else setError('Automatsko osvježavanje nije uspjelo. Prikazani statusi mogu biti zastarjeli.');
      }finally{
        if(!c.signal.aborted){if(initial)setLoading(false);initial=false;schedule();}
      }
    }
    load();return()=>{c.abort();clearTimeout(timer);};
  },[revision,onLogout]);
  useEffect(() => {
    if (!editor) return;
    const node = dialog.current;
    focus.current = document.activeElement;
    if (typeof node.showModal === "function") node.showModal();
    else node.setAttribute("open", "");
    return () => {
      if (node.open && typeof node.close === "function") node.close();
      else node.removeAttribute("open");
      if (focus.current?.isConnected) focus.current.focus();
    };
  }, [Boolean(editor)]);
  function openDraft() {
    setDraft({
      name: "",
      phone_number: "",
      provider_channel_id: "",
      channel_type: "shared",
    });
    setEditor({ create: true });
    setNotice("");
    setFormError("");
  }
  async function saveDraft(e) {
    e.preventDefault();
    if (lock.current || !editor?.create) return;
    lock.current = true;
    setBusy(true);
    setFormError("");
    try {
      await request(base, { body: draft });
      if (mounted.current) {
        setEditor(null);
        setNotice(
          "Neaktivan kanal je kreiran. Konfiguracija i aktivacija slijede zasebno.",
        );
        setQuery("");
        setType("all");
        setStatus("all");
        setRevision((v) => v + 1);
      }
    } catch (e) {
      if (mounted.current) {
        if (e.status === 401) onLogout();
        else setFormError(e.message);
      }
    } finally {
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  async function checkChannel(c) {
    if (checkLock.current) return;
    checkLock.current = true;
    setChecking(c.id);
    setChecks((old) => ({ ...old, [c.id]: null }));
    setCheckErrors((old) => ({ ...old, [c.id]: "" }));
    try {
      const result = await request(
        `${base}/${encodeURIComponent(c.id)}/check-configuration`,
        { body: {} },
      );
      if (mounted.current) setChecks((old) => ({ ...old, [c.id]: result }));
    } catch (e) {
      if (mounted.current) {
        if (e.status === 401) onLogout();
        else setCheckErrors((old) => ({ ...old, [c.id]: e.message }));
      }
    } finally {
      checkLock.current = false;
      if (mounted.current) setChecking("");
    }
  }
  function openDraftEdit(c, remove=false){
    setDraft({name:c.name,phone_number:c.phone_number,provider_channel_id:c.draft_provider_id,channel_type:c.channel_type});
    setEditor({...c,draftChange:remove?'delete':'edit'});setNotice('');setFormError('');
  }
  async function saveDraftChange(e){
    e.preventDefault();if(lock.current||checkLock.current||!editor?.draftChange)return;
    const removing=editor.draftChange==='delete';const id=editor.id;
    lock.current=true;setBusy(true);setFormError('');
    try{
      await request(`${base}/${encodeURIComponent(id)}/${removing?'delete-draft':'edit-draft'}`,{body:removing?{version:editor.version}:{...draft,version:editor.version}});
      if(mounted.current){setEditor(null);setChecks(old=>({...old,[id]:null}));setCheckErrors(old=>({...old,[id]:''}));setNotice(removing?'Neiskorišteni kanal je obrisan.':'Podaci kanala su spremljeni. Ponovno provjerite konfiguraciju.');setRevision(v=>v+1);}
    }catch(e){if(mounted.current){if(e.status===401)onLogout();else setFormError(e.message);}}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  function openStatus(c){setEditor({...c,statusChange:true});setWebhookConfirmed(false);setNotice('');setFormError('');}
  async function saveStatus(e){e.preventDefault();if(lock.current||checkLock.current||!editor?.statusChange)return;const desired=editor.status==='active'?'inactive':'active';if(desired==='active'&&!webhookConfirmed)return;lock.current=true;setBusy(true);setFormError('');try{await request(`${base}/${encodeURIComponent(editor.id)}/status`,{body:{status:desired,version:editor.version,webhook_confirmed:webhookConfirmed?'yes':'no'}});if(mounted.current){setEditor(null);setChecks(old=>({...old,[editor.id]:null}));setCheckErrors(old=>({...old,[editor.id]:''}));setNotice(desired==='active'?'Kanal je aktiviran. Supervisor će pokrenuti worker.':'Kanal je deaktiviran. Worker će dovršiti zaustavljanje.');setRevision(v=>v+1);}}catch(e){if(mounted.current){if(e.status===401)onLogout();else setFormError(e.message);}}finally{lock.current=false;if(mounted.current)setBusy(false);}}
  function open(c) {
    setEditor(c);
    setSalon("");
    setNotice("");
    setFormError("");
  }
  function close() {
    if (!lock.current) setEditor(null);
  }
  async function save(e) {
    e.preventDefault();
    if (lock.current || !editor || !salon) return;
    lock.current = true;
    setBusy(true);
    setFormError("");
    try {
      await request(`${base}/${encodeURIComponent(editor.id)}/link`, {
        body: { salon_id: salon },
      });
      if (mounted.current) {
        setEditor(null);
        setNotice("Salon je povezan s kanalom.");
        setRevision((v) => v + 1);
      }
    } catch (e) {
      if (mounted.current) {
        if (e.status === 401) onLogout();
        else setFormError(e.message);
      }
    } finally {
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  const term = query.trim().toLocaleLowerCase("hr");
  const channels = (data?.channels || []).filter(
    (c) =>
      (type === "all" || c.channel_type === type) &&
      (status === "all" || c.status === status) &&
      [
        c.name,
        c.phone_number,
        c.provider,
        ...c.salons.flatMap((s) => [s.name, s.tenant_name, s.city]),
      ]
        .join(" ")
        .toLocaleLowerCase("hr")
        .includes(term),
  );
  return (
    <div className={`${styles.page} ${ui.mobilePage}`}>
      <section className={`${styles.panel} ${ui.channelPanel}`}>
        <div className={`${styles.heading} ${ui.toolbar}`}>
          <div>
            <h2>Pregled WhatsApp kanala</h2>
            <p>
              Basic dijeli broj, Pro ima vlastiti broj. Konfiguracija, status kanala i aktivnost workera prikazuju se odvojeno. Popis se automatski osvježava svakih 5 sekundi dok je stranica vidljiva.
            </p>
          </div>
          <div className={styles.actions}>
            <button
              disabled={loading}
              onClick={() => setRevision((v) => v + 1)}
            >
              Osvježi
            </button>
            <button
              className={styles.primary}
              disabled={loading}
              onClick={openDraft}
            >
              Novi kanal
            </button>
          </div>
        </div>
        {data && (
          <div className={ui.summary}>
            {[
              ["Ukupno kanala", data.channels.length],
              [
                "Aktivni",
                data.channels.filter((c) => c.status === "active").length,
              ],
              [
                "Neaktivni",
                data.channels.filter((c) => c.status !== "active").length,
              ],
            ].map(([label, n]) => (
              <div key={label} className={ui.metric}>
                <span>{label}</span>
                <strong>{n}</strong>
              </div>
            ))}
          </div>
        )}
        <div className={`${styles.filters} ${ui.channelFilters}`}>
          <label>
            Pretraži
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Naziv, broj ili salon"
            />
          </label>
          <label>
            Paket
            <select value={type} onChange={(e) => setType(e.target.value)}>
              <option value="all">Svi paketi</option>
              <option value="shared">Basic</option>
              <option value="dedicated">Pro</option>
            </select>
          </label>
          <label>
            Status
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="all">Svi statusi</option>
              {Object.entries(labels).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        </div>
        {notice && (
          <p role="status" className={styles.notice}>
            {notice}
          </p>
        )}
        {error && (
          <p role="alert" className={styles.error}>
            {error}
          </p>
        )}
        {loading ? (
          <p role="status">Učitavanje kanala…</p>
        ) : (
          data && (
            <>
              <p>
                {channels.length} kanala · {data.available_salons.length}{" "}
                aktivnih salona bez prethodne veze
              </p>
              <div className={ui.channelGrid}>
                {channels.map((c) => {
                  const linkDisabled =
                    c.status !== "active" ||
                    (c.channel_type === "dedicated" &&
                      (c.previously_assigned || c.salons.length > 0)) ||
                    !data.available_salons.length;
                  const linkHint =
                    c.status !== "active"
                      ? "Kanal prvo mora biti aktivan."
                      : c.channel_type === "dedicated" &&
                          (c.previously_assigned || c.salons.length > 0)
                        ? "Pro kanal je zauzet."
                        : !data.available_salons.length
                          ? "Nema dostupnih salona bez prethodne veze."
                          : "";
                  return (
                    <article key={c.id} className={ui.channelCard}>
                      <div className={ui.channelHead}>
                        <span className={ui.channelIcon} aria-hidden="true">
                          <svg
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="1.7"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          >
                            <path d="M20.5 11.5a8.5 8.5 0 0 1-12.7 7.4L4 20l1.1-3.8a8.5 8.5 0 1 1 15.4-4.7Z" />
                            <path d="M8 8c0 4 4 8 8 8" />
                          </svg>
                        </span>
                        <div className={ui.identity}>
                          <h3>{c.name}</h3>
                          <p className={ui.phone}>{c.phone_number}</p>
                          <div className={ui.tags}>
                            <span className={ui.tag}>
                              {c.channel_type === "shared"
                                ? "Basic · zajednički broj"
                                : "Pro · zaseban broj"}
                            </span>
                            <span className={ui.tag}>
                              {c.provider === "whapi" ? "Whapi" : c.provider}
                            </span>
                          </div>
                        </div>
                        <span
                          className={`${ui.state} ${c.status === "active" ? ui.good : c.status === "suspended" ? ui.warn : ui.neutral}`}
                        >
                          {labels[c.status] || c.status}
                        </span>
                      </div>
                      <div className={ui.section}>
                        <div className={ui.sectionHeading}>
                          <strong>Povezani saloni ({c.salons.length})</strong>
                        </div>
                        <div className={ui.salonRows}>
                          {c.salons.map((s) => (
                            <div key={s.id} className={ui.salonRow}>
                              <div>
                                <strong>{s.name}</strong>
                                <small>
                                  {s.city} · {s.tenant_name}
                                </small>
                              </div>
                              <span
                                className={`${ui.state} ${s.available ? ui.good : ui.neutral}`}
                              >
                                {s.available ? "Aktivan" : "Neaktivan"}
                              </span>
                            </div>
                          ))}
                          {!c.salons.length && (
                            <p className={ui.empty}>Nema povezanih salona.</p>
                          )}
                        </div>
                        <div className={ui.cardActions}>
                          <button
                            className={styles.primary}
                            disabled={linkDisabled || busy || !!checking}
                            onClick={() => open(c)}
                          >
                            Poveži salon
                          </button>
                        </div>
                        {linkHint && <p className={ui.hint}>{linkHint}</p>}
                      </div>
                      <div className={ui.section}>
                        <RuntimeStatus runtime={c.runtime} />
                      </div>
                      <div className={ui.section}>
                        <div className={ui.sectionHeading}>
                          <strong>Provjera konfiguracije</strong>
                        </div>
                        {c.status === "inactive" && c.setup && (
                          <SetupDetails setup={c.setup} />
                        )}
                        <div className={ui.cardActions}>
                          <button
                            type="button"
                            disabled={!!checking || loading || busy}
                            onClick={() => checkChannel(c)}
                          >
                            {checking === c.id
                              ? "Provjera…"
                              : "Provjeri konfiguraciju"}
                          </button>
                        </div>
                        {checkErrors[c.id] && (
                          <p role="alert" className={styles.error}>
                            {checkErrors[c.id]}
                          </p>
                        )}
                        {checks[c.id] && <Diagnostics result={checks[c.id]} />}
                      </div>
                    
    <div className={ui.section}><div className={ui.sectionHeading}><strong>Status kanala</strong></div>{c.status==='suspended'?<p className={ui.hint}>Suspendirani kanal zahtijeva zaseban postupak.</p>:<><div className={ui.cardActions}><button type="button" className={c.status==='inactive'?styles.primary:ui.deactivate} disabled={!c.runtime||!c.version||!!checking||busy||loading} onClick={()=>openStatus(c)}>{c.status==='active'?'Deaktiviraj kanal':'Aktiviraj kanal'}</button></div>{!c.runtime&&<p className={ui.hint}>Promjena statusa dostupna je samo za kanale dopuštene u dinamičkom runtimeu.</p>}</>}</div>
        {c.draft_editable&&<div className={ui.section}><div className={ui.sectionHeading}><strong>Upravljanje nacrtom</strong></div><p className={ui.hint}>Ovaj kanal još nije korišten. Možete ispraviti podatke ili ga trajno ukloniti iz Reservixa.</p><div className={ui.cardActions}><button type="button" disabled={busy||loading||!!checking} onClick={()=>openDraftEdit(c)}>Uredi kanal</button><button type="button" className={ui.deactivate} disabled={busy||loading||!!checking} onClick={()=>openDraftEdit(c,true)}>Izbriši kanal</button></div></div>}
</article>
                  );
                })}
              </div>
              {!channels.length && <p>Nema rezultata.</p>}
            </>
          )
        )}
      </section>
      {editor && (
        <dialog
          ref={dialog}
          className={`${styles.dialog} ${ui.channelDialog}`}
          aria-labelledby="channel-link-title"
          onCancel={(e) => {
            e.preventDefault();
            close();
          }}
        >
          {editor.draftChange?<form className={styles.form} onSubmit={saveDraftChange}><h2 id="channel-link-title">{editor.draftChange==='delete'?'Izbriši neiskorišteni kanal':'Uredi neaktivan kanal'}</h2>{editor.draftChange==='delete'?<><p>{editor.name} · {editor.phone_number}</p><p className={ui.statusWarning}>Kanal će biti trajno uklonjen iz Reservixa. Ovo ne briše Whapi kanal niti otkazuje njegovu pretplatu. Audit zapis ostaje.</p></>:<><label>Naziv kanala<input required maxLength={150} disabled={busy} value={draft.name} onChange={e=>setDraft(v=>({...v,name:e.target.value}))}/></label><label>WhatsApp broj<input type="tel" required maxLength={16} disabled={busy} value={draft.phone_number} onChange={e=>setDraft(v=>({...v,phone_number:e.target.value}))}/></label><label>Whapi Channel ID<input required maxLength={255} autoComplete="off" disabled={busy} value={draft.provider_channel_id} onChange={e=>setDraft(v=>({...v,provider_channel_id:e.target.value}))}/></label><label>Vrsta kanala<select disabled={busy} value={draft.channel_type} onChange={e=>setDraft(v=>({...v,channel_type:e.target.value}))}><option value="shared">Basic · zajednički broj</option><option value="dedicated">Pro · zaseban broj</option></select></label><p>Kanal ostaje neaktivan. UUID i nazivi konfiguracijskih varijabli ostaju isti.</p></>}{formError&&<p role="alert" className={styles.error}>{formError}</p>}<div className={styles.actions}><button type="button" disabled={busy} onClick={close}>Odustani</button><button type="submit" className={editor.draftChange==='delete'?ui.deactivate:styles.primary} disabled={busy}>{busy?'Spremanje…':editor.draftChange==='delete'?'Potvrdi brisanje':'Spremi promjene'}</button></div></form>:editor.statusChange?<form className={styles.form} onSubmit={saveStatus}><h2 id="channel-link-title">{editor.status==='active'?'Deaktiviraj WhatsApp kanal':'Aktiviraj WhatsApp kanal'}</h2><p>{editor.name} · {editor.phone_number}</p>{editor.status==='active'?<><p className={ui.statusWarning}>Bot neće primati nove rezervacije ni odgovarati na ovom broju za sve povezane salone. Njihovi računi i postojeće veze ostaju nepromijenjeni.</p><p>Sustav neće deaktivirati kanal s potvrđenim terminima koji nisu završili ili porukama na čekanju/slanju. Whapi pretplata se ne otkazuje.</p></>:<><p>Backend ponovno provjerava token, secret, Whapi autorizaciju, ID i broj. Postojeće sigurnosne blokade ostaju na snazi.</p><label className={ui.webhookConfirm}><input type="checkbox" checked={webhookConfirmed} disabled={busy} onChange={e=>setWebhookConfirmed(e.target.checked)}/>Webhook URL i secret postavljeni su u Whapiju.</label><p>Ovo je ručna potvrda konfiguracije, ne dokaz isporuke webhooka. Nakon aktivacije testiraj stvarnu poruku.</p></>}{formError&&<p role="alert" className={styles.error}>{formError}</p>}<div className={styles.actions}><button type="button" disabled={busy} onClick={close}>Odustani</button><button type="submit" className={editor.status==='active'?ui.deactivate:styles.primary} disabled={busy||(editor.status==='inactive'&&!webhookConfirmed)}>{busy?'Provjera i spremanje…':editor.status==='active'?'Potvrdi deaktivaciju':'Potvrdi aktivaciju'}</button></div></form>:editor.create ? (
            <form className={styles.form} onSubmit={saveDraft}>
              <h2 id="channel-link-title">Novi WhatsApp kanal</h2>
              <p>
                Kanal će ostati neaktivan do zasebne provjere konfiguracije. Ne
                kupuje se broj niti povezuje Whapi.
              </p>
              <label>
                Naziv kanala
                <input
                  required
                  maxLength={150}
                  disabled={busy}
                  value={draft.name}
                  onChange={(e) =>
                    setDraft((v) => ({ ...v, name: e.target.value }))
                  }
                />
              </label>
              <label>
                WhatsApp broj
                <input
                  type="tel"
                  required
                  maxLength={16}
                  placeholder="+387…"
                  disabled={busy}
                  value={draft.phone_number}
                  onChange={(e) =>
                    setDraft((v) => ({ ...v, phone_number: e.target.value }))
                  }
                />
              </label>
              <label>
                Whapi Channel ID
                <input
                  required
                  maxLength={255}
                  autoComplete="off"
                  disabled={busy}
                  value={draft.provider_channel_id}
                  onChange={(e) =>
                    setDraft((v) => ({
                      ...v,
                      provider_channel_id: e.target.value,
                    }))
                  }
                />
              </label>
              <p>Unesi ID kanala, ne API token. Provider: Whapi.</p>
              <label>
                Vrsta kanala
                <select
                  disabled={busy}
                  value={draft.channel_type}
                  onChange={(e) =>
                    setDraft((v) => ({ ...v, channel_type: e.target.value }))
                  }
                >
                  <option value="shared">Basic · zajednički broj</option>
                  <option value="dedicated">Pro · zaseban broj</option>
                </select>
              </label>
              {formError && (
                <p role="alert" className={styles.error}>
                  {formError}
                </p>
              )}
              <div className={styles.actions}>
                <button type="button" disabled={busy} onClick={close}>
                  Odustani
                </button>
                <button
                  className={styles.primary}
                  disabled={
                    busy ||
                    !draft.name.trim() ||
                    !draft.phone_number.trim() ||
                    !draft.provider_channel_id.trim()
                  }
                  type="submit"
                >
                  {busy ? "Spremanje…" : "Kreiraj neaktivan kanal"}
                </button>
              </div>
            </form>
          ) : (
            <form className={styles.form} onSubmit={save}>
              <h2 id="channel-link-title">Poveži salon</h2>
              <p>
                {editor.name} · {editor.phone_number}
              </p>
              <label>
                Salon
                <select
                  required
                  disabled={busy}
                  value={salon}
                  onChange={(e) => setSalon(e.target.value)}
                >
                  <option value="">Odaberite salon</option>
                  {data.available_salons.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} · {s.city} · {s.tenant_name}
                    </option>
                  ))}
                </select>
              </label>
              <p>
                Salon postaje dostupan na ovom broju. Postojeće veze se ne
                mijenjaju. Provjerite da su WhatsApp kanal i worker spremni
                prije povezivanja.
              </p>
              {formError && (
                <p role="alert" className={styles.error}>
                  {formError}
                </p>
              )}
              <div className={styles.actions}>
                <button type="button" disabled={busy} onClick={close}>
                  Odustani
                </button>
                <button
                  className={styles.primary}
                  disabled={busy || !salon}
                  type="submit"
                >
                  {busy ? "Spremanje…" : "Potvrdi povezivanje"}
                </button>
              </div>
            </form>
          )}
        </dialog>
      )}
    </div>
  );
}
