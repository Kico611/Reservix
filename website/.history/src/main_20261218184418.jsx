import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
const contact =
  "https://wa.me/385958035930?text=" +
  encodeURIComponent(
    "Pozdrav! Zanima me Reservix i želio bih saznati više o sustavu.",
  );
const messages = [
  ["out", "Pozdrav! Imate li slobodan termin za šišanje sutra?"],
  ["in", "Pozdrav! Odaberite željeno vrijeme:"],
  ["in", "14:00 · 16:00 · 17:30"],
  ["out", "16:00"],
  ["in", "✓ Termin je potvrđen za sutra u 16:00. Vidimo se!"],
];
const features = [
  ["clock", "Dostupan 24/7", "Rezervacije i izvan radnog vremena."],
  [
    "calendar",
    "Automatske rezervacije",
    "Klijenti sami biraju slobodne termine.",
  ],
  ["repeat", "Promjena i otkazivanje", "Jednostavno upravljanje terminima."],
  ["bell", "Potvrde i podsjetnici", "Obavijesti o rezerviranim terminima."],
  ["screen", "Pregledan raspored", "Sve rezervacije na jednom mjestu."],
  ["chat", "Bez dodatnih aplikacija", "Klijenti koriste poznati WhatsApp."],
];
const paths = {
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </>
  ),
  calendar: (
    <>
      <rect x="3" y="5" width="18" height="16" rx="3" />
      <path d="M7 3v4m10-4v4M3 10h18" />
    </>
  ),
  repeat: <path d="M4 8h15l-4-4m4 4-4 4M20 16H5l4-4m-4 4 4 4" />,
  bell: <path d="M5 17h14l-2-4V9a5 5 0 0 0-10 0v4l-2 4Zm5 3h4" />,
  screen: (
    <>
      <rect x="3" y="4" width="18" height="13" rx="2" />
      <path d="M8 21h8m-4-4v4" />
    </>
  ),
  chat: <path d="M21 11a9 9 0 0 1-13 8l-5 2 2-5a9 9 0 1 1 16-5Z" />,
};
function Icon({ name }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name]}
    </svg>
  );
}
function CTA({ children = "Zatraži demonstraciju", className = "" }) {
  return (
    <a
      className={"btn " + className}
      href={contact}
      target="_blank"
      rel="noreferrer"
    >
      {children} <span aria-hidden="true">↗</span>
    </a>
  );
}
function Phone() {
  const [count, setCount] = useState(5);
  useEffect(() => {
    if (count >= 5) return;
    const t = setTimeout(() => setCount((c) => c + 1), 850);
    return () => clearTimeout(t);
  }, [count]);
  return (
    <div className="phone">
      <div className="notch" />
      <div className="phonehead">
        <span className="avatar">R</span>
        <div>
          <b>Reservix</b>
          <small>WhatsApp asistent</small>
        </div>
        <span>⋮</span>
      </div>
      <div className="conversation">
        {messages.slice(0, count).map(([side, msg], i) => (
          <div key={i} className={"bubble " + side}>
            {msg}
            <small>16:20 {side === "out" ? "✓✓" : ""}</small>
          </div>
        ))}
      </div>
      <button
        className="replay"
        onClick={() => setCount(0)}
        disabled={count < 5}
      >
        ↻ Ponovi demonstraciju
      </button>
    </div>
  );
}
function Dashboard() {
  return (
    <div className="dashboard">
      <aside>
        <b>Reservix</b>
        {["Rezervacije", "Kalendar", "Usluge", "Zaposlenici", "Postavke"].map(
          (x) => (
            <div key={x}>{x}</div>
          ),
        )}
      </aside>
      <div className="dashbody">
        <div className="dashheading">
          Rezervacije <span>Danas</span>
        </div>
        <div className="stats">
          <div>
            <b>5</b>
            <small>Termina</small>
          </div>
          <div>
            <b>2</b>
            <small>Slobodna</small>
          </div>
        </div>
        {["09:00", "10:30", "13:00", "16:00", "17:30"].map((t, i) => (
          <div className={"slot " + (i === 3 ? "selected" : "")} key={t}>
            <span>{t}</span>
            <b>{i % 2 ? "Šišanje i brada" : "Šišanje"}</b>
            <small>✓</small>
          </div>
        ))}
        <small className="sample">Ilustrativni prikaz sučelja</small>
      </div>
    </div>
  );
}
function App() {
  const [menu, setMenu] = useState(false);
  return (
    <>
      <header className="wrap nav">
        <a href="#" aria-label="Reservix početna">
          <img src="/logo-dark.svg" alt="Reservix" />
        </a>
        <button
          className="menu"
          aria-label="Izbornik"
          aria-expanded={menu}
          onClick={() => setMenu(!menu)}
        >
          ☰
        </button>
        <nav className={menu ? "open" : ""}>
          {[
            ["kako", "Kako funkcionira"],
            ["prednosti", "Prednosti"],
            ["cijene", "Cijene"],
            ["kontakt", "Kontakt"],
          ].map(([id, label]) => (
            <a key={id} href={"#" + id} onClick={() => setMenu(false)}>
              {label}
            </a>
          ))}
        </nav>
        <CTA className="navcta" />
      </header>
      <main>
        <section className="hero wrap">
          <div className="intro">
            <div className="eyebrow">
              <Icon name="chat" /> WhatsApp asistent za salone
            </div>
            <h1>
              Vaš salon.
              <br />
              Vaši termini.
              <br />
              <em>Bez telefonskih poziva.</em>
            </h1>
            <p>
              Reservix automatski dogovara termine s vašim klijentima putem
              WhatsAppa. Vi se posvetite poslu, a Reservix brine o
              rezervacijama.
            </p>
            <div className="actions">
              <CTA />
              <a className="btn secondary" href="#kako">
                ▷ Kako funkcionira
              </a>
            </div>
            <div className="micro">
              ✓ Dostupan 24/7 <span>✓ Bez dodatnih aplikacija</span> <span>✓ Bez registracije klijenta</span>
            </div>
          </div>
          <div className="visual">
            <Dashboard />
            <Phone />
          </div>
        </section>
        <section className="wrap problem">
          <div>
            <span className="kicker">REZERVACIJE BEZ KOMPLIKACIJA</span>
            <h2>
              Bez novih aplikacija.
              <br />
              Bez poziva.
              <br />
              <span style={{ color: "#4ADE80" }}>Samo WhatsApp.</span>
            </h2>
          </div>
          <p>
            Vaši klijenti rezerviraju termine kroz WhatsApp razgovor, dok
            Reservix automatski upravlja rezervacijama vašeg salona. Bez
            dodatnih aplikacija i registracije.
          </p>
        </section>
        <section className="wrap section" id="kako">
          <span className="kicker">JEDNOSTAVAN PROCES</span>
          <h2>Od poruke do rezervacije.</h2>
          <div className="three">
            {[
              ["chat", "Klijent pošalje poruku", "Izravno preko WhatsAppa."],
              [
                "calendar",
                "Odabere termin",
                "Reservix prikazuje dostupne termine.",
              ],
              [
                "screen",
                "Termin je rezerviran",
                "Rezervacija se prikazuje u sustavu salona.",
              ],
            ].map(([icon, title, desc], i) => (
              <article key={title}>
                <div className="step">0{i + 1}</div>
                <Icon name={icon} />
                <h3>{title}</h3>
                <p>{desc}</p>
              </article>
            ))}
          </div>
        </section>
        <section className="wrap section" id="prednosti">
          <span className="kicker">SVE NA JEDNOM MJESTU</span>
          <h2>Vaš salon, bolje organiziran.</h2>
          <div className="features">
            {features.map(([icon, title, desc]) => (
              <article key={title}>
                <Icon name={icon} />
                <h3>{title}</h3>
                <p>{desc}</p>
              </article>
            ))}
          </div>
        </section>
        <section className="wrap section pricing" id="cijene">
          <span className="kicker">PAKETI</span>
          <h2>Odaberite svoj Reservix.</h2>
          <p>Dva paketa, ovisno o načinu komunikacije s klijentima.</p>
          <div className="plans">
            {[
              [
                "Basic",
                "20,00",
                "Za salone koji žele jednostavan početak.",
                [
                  "Automatske rezervacije 24/7",
                  "Potvrde i podsjetnici",
                  "Promjena i otkazivanje termina",
                  "Vlastito administratorsko sučelje",
                  "Zajednički Reservix WhatsApp broj",
                ],
              ],
              [
                "Pro",
                "50,00",
                "Za salone koji žele vlastiti identitet.",
                [
                  "Sve iz Basic paketa",
                  "Zaseban WhatsApp broj salona",
                  "Personalizirana komunikacija",
                  "Zaseban WhatsApp kanal",
                ],
              ],
            ].map(([name, price, desc, items]) => (
              <article className={name === "Pro" ? "pro" : ""} key={name}>
                <h3>{name}</h3>
                <div className="price">
                  {price} € <small>/ mjesečno</small>
                </div>
                <p>{desc}</p>
                <ul>
                  {items.map((x) => (
                    <li key={x}>{x}</li>
                  ))}
                </ul>
                <CTA className={name === "Basic" ? "secondary" : ""}>
                  Zanima me {name}
                </CTA>
              </article>
            ))}
          </div>
        </section>
        <section className="wrap final" id="kontakt">
          <div>
            <h2>
              Manje poruka.
              <br />
              Više vremena za klijente.
            </h2>
            <p>Javite nam se na Instagramu i upoznajte Reservix.</p>
          </div>
          <CTA>Kontaktirajte nas</CTA>
        </section>
      </main>
      <footer className="wrap">
        <img src="/logo-dark.svg" alt="Reservix" />
        <span>© {new Date().getFullYear()} Reservix</span>
        <a href={contact} target="_blank" rel="noreferrer">
          Instagram ↗
        </a>
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
