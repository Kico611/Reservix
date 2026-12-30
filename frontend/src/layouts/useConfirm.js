import {useCallback,useEffect,useRef} from 'react';
import './confirmDialog.css';

// A single native modal in the top layer, including above existing form sheets.
// Native focus containment and inert background; no replacement of window.confirm.
let active=null;
function confirmDialog(owner,message,{title='Potvrdite radnju',confirmLabel='Potvrdi',danger=false}={}) {
  if(active)return Promise.resolve(false);
  return new Promise(resolve=>{
    const previous=document.activeElement;
    const dialog=document.createElement('dialog');
    dialog.className='rsvx-confirm';
    dialog.setAttribute('aria-labelledby','rsvx-confirm-title');
    dialog.setAttribute('aria-describedby','rsvx-confirm-message');
    dialog.setAttribute('aria-modal','true');
    if(danger)dialog.dataset.danger='true';
    const body=document.createElement('div');body.className='rsvx-confirm-body';
    const icon=document.createElement('span');icon.className='rsvx-confirm-icon';icon.setAttribute('aria-hidden','true');icon.textContent=danger?'!':'?';
    const heading=document.createElement('h2');heading.id='rsvx-confirm-title';heading.textContent=title;
    const description=document.createElement('p');description.id='rsvx-confirm-message';description.textContent=message;
    const buttons=document.createElement('div');buttons.className='rsvx-confirm-actions';
    const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Odustani';cancel.className='rsvx-confirm-cancel';
    const accept=document.createElement('button');accept.type='button';accept.textContent=confirmLabel;accept.className='rsvx-confirm-accept';
    buttons.append(cancel,accept);body.append(icon,heading,description,buttons);dialog.append(body);
    let settled=false;
    const finish=value=>{
      if(settled)return;settled=true;
      if(active?.owner===owner)active=null;
      if(dialog.open&&typeof dialog.close==='function')dialog.close();
      dialog.remove();
      if(previous?.isConnected&&typeof previous.focus==='function')previous.focus({preventScroll:true});
      resolve(value);
    };
    active={owner,finish};
    cancel.addEventListener('click',()=>finish(false));
    accept.addEventListener('click',()=>finish(true));
    dialog.addEventListener('cancel',event=>{event.preventDefault();finish(false);});
    dialog.addEventListener('close',()=>finish(false));
    document.body.append(dialog);
    try {
      if(typeof dialog.showModal==='function')dialog.showModal();
      else dialog.setAttribute('open',''); // DOM test environments without native dialog.
      cancel.focus({preventScroll:true});
    } catch {finish(false);}
  });
}
export function useConfirm(){
  const owner=useRef({}),mounted=useRef(true);
  useEffect(()=>{
    mounted.current=true;
    return()=>{mounted.current=false;if(active?.owner===owner.current)active.finish(false);};
  },[]);
  return useCallback((message,options)=>mounted.current?confirmDialog(owner.current,message,options):Promise.resolve(false),[]);
}
