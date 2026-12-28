import {useRef, useState} from 'react';
import {Link} from 'react-router-dom';
import {authApi} from './authApi';
import {MIN_PASSWORD_LENGTH, PASSWORD_HINT, newPasswordError} from './passwordPolicy';
import styles from './AuthPage.module.css';
import brandLogo from './reservix-logo.svg';

function Icon({name}) {
  const shapes = {
    eye: <><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z"/><circle cx="12" cy="12" r="2.5"/></>,
    hidden: <><path d="m3 3 18 18M10 6.2a12 12 0 0 1 2-.2c6.5 0 10 6 10 6a19 19 0 0 1-3.2 3.8M6 6.9A19 19 0 0 0 2 12s3.5 6 10 6a12 12 0 0 0 4.2-.8"/></>,
    lock: <><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 1 1 8 0v3m-4 4v3"/></>,
    arrow: <path d="M5 12h14m-6-6 6 6-6 6"/>,
    check: <path d="m5 12 4 4 10-10"/>,
    calendar: <><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18m4 5h2m4 0h2"/></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{shapes[name]}</svg>;
}

export function AuthLayout({children}) {
  return <main className={styles.page}>
    <section className={styles.brandPanel} aria-label="Reservix">
      <div className={styles.brand}><img className={styles.brandLogo} src={brandLogo} alt="Reservix"/></div>
      <div className={styles.brandContent}>
        <span className={styles.eyebrow}><span className={styles.liveDot}/> VAŠ DIGITALNI ASISTENT</span>
        <h1 className={styles.heroTitle}>Više vremena za<br/> <span>ono što volite.</span></h1>
        <p className={styles.heroText}>Rezervacije, raspored i upravljanje salonom na jednom mjestu.</p>
        <div className={styles.featureCard}>
          <span className={styles.featureIcon}><Icon name="calendar"/></span>
          <div><strong>Vaš raspored, uvijek pri ruci.</strong><p>Jednostavno. Pregledno. Organizirano.</p></div>
          <span className={styles.featureCheck}><Icon name="check"/></span>
        </div>
      </div>
      <p className={styles.brandFooter}>Reservix · Pametno upravljanje terminima</p>
    </section>
    <section className={styles.formPanel}><div className={styles.formWrap}>
      <div className={styles.mobileBrand}><img className={styles.brandLogo} src={brandLogo} alt="Reservix"/></div>
      {children}
      <div className={styles.secureNote}><Icon name="lock"/> Sigurna prijava u Reservix</div>
    </div></section>
  </main>;
}

function PasswordField({id, label, name, autoComplete, minLength}) {
  const [visible, setVisible] = useState(false);
  return <div className={styles.field}>
    <label className={styles.label} htmlFor={id}>{label}</label>
    <div className={styles.passwordWrap}>
      <input className={`${styles.input} ${styles.passwordInput}`} id={id} name={name} type={visible ? 'text' : 'password'} autoComplete={autoComplete} minLength={minLength} maxLength={1024} required placeholder="••••••••••••"/>
      <button className={styles.eyeButton} type="button" onClick={() => setVisible(!visible)} aria-label={visible ? 'Sakrij lozinku' : 'Prikaži lozinku'} aria-pressed={visible}><Icon name={visible ? 'hidden' : 'eye'}/></button>
    </div>
  </div>;
}

export function LoginPage({onLogin, setupComplete = false}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  async function submit(event) {
    event.preventDefault();
    if (inFlight.current) return;
    inFlight.current = true; setBusy(true); setError('');
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const user = await authApi.login(String(data.get('username')), String(data.get('password')), data.has('remember_me'));
      onLogin(user);
    } catch (err) { setError(err.message || 'Prijava nije uspjela.'); }
    finally { inFlight.current = false; setBusy(false); }
  }
  return <AuthLayout>
    <span className={styles.kicker}>UPRAVLJAČKA PLOČA</span>
    <h2 className={styles.title}>Dobro došli natrag.</h2>
    <p className={styles.description}>Prijavite se u svoj Reservix račun.</p>
    {setupComplete && <p role="status" className={styles.success}>Lozinka je postavljena. Sada se možete prijaviti.</p>}
    <form className={styles.form} onSubmit={submit} aria-busy={busy}>
      <div className={styles.field}>
        <label className={styles.label} htmlFor="reservix-login-email">E-mail adresa</label>
        <input className={styles.input} id="reservix-login-email" name="username" type="email" autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={255} required placeholder="ime@salon.com"/>
      </div>
      <PasswordField id="reservix-login-password" label="Lozinka" name="password" autoComplete="current-password"/>
      <label className={styles.remember}><input className={styles.checkInput} type="checkbox" name="remember_me"/> Ostani prijavljen</label>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <button className={styles.primary} type="submit" disabled={busy}>{busy ? 'Prijava u tijeku…' : 'Prijavi se'}<Icon name="arrow"/></button>
    </form>
    <div className={styles.help}><Link className={styles.link} to="/setup-password">Postavljanje ili resetiranje lozinke</Link><p>Za jednokratni kod obratite se administratoru računa.</p></div>
  </AuthLayout>;
}

export function SetupPage({onComplete}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  async function submit(event) {
    event.preventDefault();
    if (inFlight.current) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const password = String(data.get('new_password'));
    if (password !== data.get('confirm_password')) { setError('Lozinke se ne podudaraju.'); return; }
    const policyError = newPasswordError(password);
    if (policyError) { setError(policyError); return; }
    inFlight.current = true; setBusy(true); setError('');
    try { await authApi.completeSetup(String(data.get('setup_token')).trim(), password); form.reset(); onComplete(); }
    catch (err) { setError(err.message || 'Postavljanje lozinke nije uspjelo.'); }
    finally { inFlight.current = false; setBusy(false); }
  }
  return <AuthLayout>
    <span className={styles.kicker}>SIGURNOST RAČUNA</span>
    <h2 className={styles.title}>Postavite lozinku.</h2>
    <p className={styles.description}>Unesite jednokratni kod koji ste dobili od administratora računa.</p>
    <form className={styles.form} onSubmit={submit} aria-busy={busy}>
      <div className={styles.field}>
        <label className={styles.label} htmlFor="reservix-setup-code">Jednokratni kod</label>
        <input className={styles.input} id="reservix-setup-code" name="setup_token" type="text" autoComplete="one-time-code" autoCapitalize="none" spellCheck={false} maxLength={1024} required placeholder="Zalijepite kod"/>
      </div>
      <PasswordField id="reservix-new-password" label="Nova lozinka" name="new_password" autoComplete="new-password" minLength={MIN_PASSWORD_LENGTH}/>
      <PasswordField id="reservix-confirm-password" label="Potvrdite lozinku" name="confirm_password" autoComplete="new-password" minLength={MIN_PASSWORD_LENGTH}/>
      <p className={styles.hint}>{PASSWORD_HINT}</p>
      {error && <p role="alert" className={styles.error}>{error}</p>}
      <button type="submit" className={styles.primary} disabled={busy}>{busy ? 'Spremanje…' : 'Postavi lozinku'}<Icon name="arrow"/></button>
    </form>
    <div className={styles.help}><Link className={styles.link} to="/login">Natrag na prijavu</Link></div>
  </AuthLayout>;
}
