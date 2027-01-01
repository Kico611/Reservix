import {useEffect,useRef,useState} from 'react';

const TIMEOUT=20000;
function bounded(promise,ms=TIMEOUT){
  let timer;
  return Promise.race([promise,new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('timeout')),ms);})]).finally(()=>clearTimeout(timer));
}
// update() can resolve before the installing worker reaches waiting.
export function waitForInstall(reg,ms=TIMEOUT){
  const worker=reg.installing;
  if(!worker)return Promise.resolve();
  return new Promise((resolve,reject)=>{
    let timer;
    const finish=error=>{clearTimeout(timer);worker.removeEventListener('statechange',inspect);error?reject(error):resolve();};
    const inspect=()=>{
      if(worker.state==='redundant')finish(new Error('Installation failed'));
      else if(['installed','activating','activated'].includes(worker.state))finish();
    };
    worker.addEventListener('statechange',inspect);
    timer=setTimeout(()=>finish(new Error('Installation timeout')),ms);
    inspect();
  });
}
export function usePwaUpdate(enabled,mandatory){
  const supported=Boolean(enabled && import.meta.env.PROD && window.isSecureContext && 'serviceWorker' in navigator);
  const [status,setStatus]=useState(supported?'checking':'ready');
  const [message,setMessage]=useState('');
  const checkRef=useRef(()=>{}),applyRef=useRef(()=>{});
  useEffect(()=>{
    if(!supported){setStatus('ready');return;}
    const sw=navigator.serviceWorker;
    let live=true,reg,checking=false,applying=false,activationTimer;
    const observed=new Set();
    let baseline=sw.controller;
    const state=(value)=>{if(live)setStatus(value);};
    const error=(text)=>{if(live)setMessage(text);};
    const inspect=()=>{
      if(!live||applying||!reg)return;
      if(reg.waiting && (reg.active||sw.controller)){state('update');return;}
      if(reg.installing){observe(reg.installing);return;}
    };
    const observe=worker=>{
      if(!worker||observed.has(worker))return;
      observed.add(worker);worker.addEventListener('statechange',inspect);
    };
    const found=()=>{observe(reg?.installing);inspect();};
    const check=async()=>{
      if(!live||checking||applying)return;
      if(reg?.waiting && (reg.active||sw.controller)){state('update');return;}
      checking=true;state('checking');error('');
      try{
        if(navigator.onLine===false)throw new Error('offline');
        if(!reg){
          const value=await bounded(sw.register('/sw.js',{scope:'/',updateViaCache:'none'}));
          if(!live)return;
          reg=value;reg.addEventListener('updatefound',found);observe(reg.installing);
        }
        if(reg.active && !reg.waiting && !reg.installing)await bounded(reg.update());
        await waitForInstall(reg);
        if(!live)return;
        if(reg.waiting && (reg.active||sw.controller))state('update');
        else if(baseline && sw.controller && baseline!==sw.controller)state('reload');
        else state('ready');
      }catch{if(live){state('error');error('Nije moguće provjeriti verziju. Provjerite internetsku vezu i pokušajte ponovno.');}}
      finally{checking=false;}
    };
    const controllerChanged=()=>{
      if(!live)return;
      if(applying){clearTimeout(activationTimer);window.location.reload();return;}
      // First ever controller is installation, not an update. Another tab may
      // activate a newer worker; do not force a reload during reservation edits.
      if(baseline && sw.controller && baseline!==sw.controller)state('reload');
      else if(sw.controller)baseline=sw.controller;
    };
    const apply=()=>{
      if(!live||applying||navigator.onLine===false)return;
      if(document.querySelector('dialog[open]:not([data-pwa-update])')){error('Prvo spremite ili zatvorite otvoreni obrazac.');return;}
      error('');
      if(!reg?.waiting){
        // No waiting worker if another tab already activated it.
        if(baseline && sw.controller && baseline!==sw.controller){window.location.reload();return;}
        check();return;
      }
      applying=true;state('applying');
      try{
        reg.waiting.postMessage({type:'SKIP_WAITING'});
        activationTimer=setTimeout(()=>{
          applying=false;
          state(reg?.waiting?'update':(baseline&&sw.controller&&baseline!==sw.controller?'reload':'error'));
          error('Ažuriranje nije potvrđeno. Pokušajte ponovno.');
        },TIMEOUT);
      }catch{applying=false;state('update');error('Ažuriranje nije uspjelo. Pokušajte ponovno.');}
    };
    const visible=()=>{if(document.visibilityState==='visible')check();};
    checkRef.current=check;applyRef.current=apply;
    sw.addEventListener('controllerchange',controllerChanged);
    window.addEventListener('focus',visible);window.addEventListener('online',visible);
    document.addEventListener('visibilitychange',visible);
    const timer=setInterval(visible,5*60*1000);
    check();
    return()=>{live=false;clearInterval(timer);clearTimeout(activationTimer);reg?.removeEventListener('updatefound',found);for(const worker of observed)worker.removeEventListener('statechange',inspect);sw.removeEventListener('controllerchange',controllerChanged);window.removeEventListener('focus',visible);window.removeEventListener('online',visible);document.removeEventListener('visibilitychange',visible);checkRef.current=()=>{};applyRef.current=()=>{};};
  },[supported]);
  useEffect(()=>{if(mandatory && supported)checkRef.current();},[mandatory,supported]);
  return {status,message,check:()=>checkRef.current(),apply:()=>applyRef.current()};
}
