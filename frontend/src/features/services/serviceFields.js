export function priceInput(value){
  const s=String(value??'').trim().replace(',','.');
  if(!s)return null;
  if(!/^\d{1,8}(\.\d{1,2})?$/.test(s))throw Error('Cijena mora biti pozitivan iznos ili nula, s najviše dvije decimale.');
  return s;
}
export function durationInput(value,optional=false){
  const s=String(value??'').trim();
  if(!s&&optional)return null;
  if(!/^\d+$/.test(s)||Number(s)<1||Number(s)>1440)throw Error('Trajanje mora biti između 1 i 1440 minuta.');
  return Number(s);
}
export function servicePayload(form){
  const name=form.name.trim();
  if(!name||name.length>150)throw Error('Unesite naziv usluge.');
  return {name,description:form.description.trim()||null,duration_minutes:durationInput(form.duration_minutes),price:priceInput(form.price),active:form.active,
    assignments:Object.entries(form.assignments).map(([employee_id,v])=>({employee_id,custom_duration_minutes:durationInput(v.custom_duration_minutes,true),custom_price:priceInput(v.custom_price)})),
    ...(form.id?{version:form.version}:{})};
}
export function serviceForm(row){
  return {id:row?.id??null,version:row?.version??null,name:row?.name??'',description:row?.description??'',duration_minutes:String(row?.duration_minutes??30),price:row?.price??'',active:row?.active??true,
    assignments:Object.fromEntries((row?.assignments??[]).map(a=>[a.employee_id,{custom_duration_minutes:a.custom_duration_minutes??'',custom_price:a.custom_price??''}]))};
}
