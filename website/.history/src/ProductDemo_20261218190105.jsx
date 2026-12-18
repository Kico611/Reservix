import React, { useEffect, useRef, useState } from "react";
import "./product-demo.css";

const messages = [
  ["out", "Pozdrav! Htio bih rezervirati termin."],
  ["in", "Pozdrav! 👋 Dobro došli. Koju uslugu želite rezervirati?\n\n1. Šišanje\n2. Šišanje i brada"],
  ["out", "Šišanje"],
  ["in", "Odlično! 😊 Dostupni termini za sutra:\n\n• 14:00\n• 16:00\n• 17:30\n\nKoji vam termin odgovara?"],
  ["out", "Može u 16:00."],
  ["in", "✅ Rezervacija je uspješna!\n\n✂️ Usluga: Šišanje\n📅 Datum: Sutra\n🕒 Vrijeme: 16:00\n\nHvala na rezervaciji. Vidimo se!"],
];
const bookings = [[0,0,"09:00","Šišanje"],[1,1,"11:00","Brada"],[3,0,"09:00","Šišanje"],[4,2,"13:00","Šišanje"],[0,3,"15:00","Brada"]];

function WaIcon({ name, size = 16 }) {
  const shapes = {
    back: <path d="m15 5-7 7 7 7" />,
    video: <><rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/></>,
    call: <path d="M7 3 4 5c-3 5 10 18 15 15l2-3-5-3-2 2c-3-1-5-3-6-6l2-2z"/>,
    smile: <><circle cx="12" cy="12" r="9"/><path d="M8 14q4 5 8 0M8 9h.1M16 9h.1"/></>,
    clip: <path d="m8 13 7-7a3 3 0 0 1 4 4l-9 9a5 5 0 0 1-7-7l9-9"/>,
    camera: <><rect x="3" y="6" width="18" height="14" rx="3"/><circle cx="12" cy="13" r="3"/><path d="m8 6 2-3h4l2 3"/></>,
    mic: <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4"/></>,
    checks: <path d="m2 12 4 4L16 6m-6 10 10-10"/>,
    wifi: <path d="M3 8q9-8 18 0M6 12q6-6 12 0m-9 4q3-3 6 0m-3 4h.1"/>,
    signal: <path d="M4 19v-4m5 4v-8m5 8V7m5 12V3"/>,
    battery: <><rect x="2" y="6" width="18" height="12" rx="2"/><path d="M22 10v4"/><rect x="4" y="8" width="14" height="8" rx="1" fill="currentColor" stroke="none"/></>,
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{shapes[name]}</svg>;
}

export default function ProductDemo() {
  const [step, setStep] = useState(0);
  const [paused, setPaused] = useState(false);
  const chat = useRef(null);
  const confirmed = step >= messages.length;
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setStep(messages.length); setPaused(true);
    }
  }, []);
  useEffect(() => {
    if (paused) return;
    const timer = setTimeout(() => setStep(s => s >= messages.length ? 0 : s + 1), confirmed ? 4500 : 1250);
    return () => clearTimeout(timer);
  }, [step, paused, confirmed]);
  useEffect(() => { if (chat.current) chat.current.scrollTop = chat.current.scrollHeight; }, [step]);
  return (
    <div className="rx-demo">
      <div className="rx-window">
        <div className="rx-browser"><span>● ● ●</span><span>▣ &nbsp; Reservix / Kalendar</span><span>⋯</span></div>
        <div className="rx-app">
          <div className="rx-sidebar"><strong>Reservix<span>●</span></strong><small>DEMO SALON</small>{["Pregled", "Kalendar", "Rezervacije", "Usluge", "Zaposlenici", "Postavke"].map((x,i)=><div key={x} className={i===1?"active":""}><span>{["▦","▣","☷","◇","♙","⚙"][i]}</span>{x}</div>)}</div>
          <div className="rx-content">
            <div className="rx-heading"><div><small>RADNI PROSTOR / KALENDAR</small><strong>Kalendar termina</strong></div><span className="rx-add">+ Novi termin</span></div>
            <div className="rx-stats"><div><small>Rezervacije</small><b>{confirmed?6:5}</b></div><div><small>Potvrđeno</small><b>{confirmed?6:5}</b></div></div>
            <div className="rx-week"><b>Tjedni pregled</b><span>‹ &nbsp; Ovaj tjedan &nbsp; ›</span></div>
            <div className="rx-calendar">
              <div className="rx-days"><span></span>{["Pon","Uto","Sri","Čet","Pet"].map(d=><span key={d}>{d}</span>)}</div>
              <div className="rx-grid">
                {["09:00","11:00","13:00","15:00","17:00"].map(t=><div className="rx-hour" key={t}>{t}</div>)}
                {bookings.map(([col,row,time,name])=><div key={col+":"+row} className="rx-booking" style={{left:`${12+col*17.6}%`,top:`${row*20+2}%`}}><b>{time}</b><span>{name}</span></div>)}
                {confirmed && <div className="rx-booking rx-new" style={{left:"47.2%",top:"72%"}}><b>16:00</b><span>Šišanje</span></div>}
              </div>
            </div>
            <small className="rx-disclaimer">Demonstracijski prikaz sučelja</small>
          </div>
        </div>
      </div>
      <div className="rx-phone">
        <div className="rx-status"><b>16:20</b><i/><span><WaIcon name="signal" size={12}/><WaIcon name="wifi" size={12}/><WaIcon name="battery" size={16}/></span></div>
        <div className="rx-chathead"><WaIcon name="back" size={18}/><div className="rx-avatar"><img src="/logo-dark.svg" alt=""/></div><div className="rx-contact"><b>Reservix</b><small>{!confirmed && step%2===1 ? "tipka…":"online"}</small></div><WaIcon name="video"/><WaIcon name="call"/></div>
        <div className="rx-chat" ref={chat}><div className="rx-date">Danas</div>{messages.slice(0,step).map(([side,msg],i)=><div className={`rx-bubble ${side}`} key={i}>{msg}<small>16:20 {side==="out"&&<span><WaIcon name="checks" size={13}/></span>}</small></div>)}{!confirmed && step%2===1 && <div className="rx-typing"><i/><i/><i/></div>}</div>
        <div className="rx-composer"><div className="rx-input"><WaIcon name="smile"/><span>Poruka</span><WaIcon name="clip"/><WaIcon name="camera"/></div><b><WaIcon name="mic" size={17}/></b></div><div className="rx-home"/>
      </div>
      {confirmed && <div className="rx-toast"><span>✓</span><div><b>Nova rezervacija</b><small>Šišanje · Sutra u 16:00</small><small>Potvrđeno putem WhatsAppa</small></div></div>}
      <div className="rx-controls"><button type="button" onClick={()=>setPaused(p=>!p)}>{paused?"▶ Nastavi":"Ⅱ Pauziraj"}</button><button type="button" onClick={()=>{setStep(0);setPaused(false);}}>↻ Ponovi</button></div>
    </div>
  );
}
