export const weekdays=['Ponedjeljak','Utorak','Srijeda','Četvrtak','Petak','Subota','Nedjelja'];
export function shiftDate(day,delta){const d=new Date(`${day}T12:00:00Z`);d.setUTCDate(d.getUTCDate()+delta);return d.toISOString().slice(0,10);}
export const copyRows=rows=>rows.map(row=>row===null?null:row.map(pair=>[...pair]));
export function effective(standard,exceptions){return copyRows(exceptions.map((row,i)=>row===null?standard[i]:row));}
export function validateRows(rows){return rows.every(row=>row===null||(row.length<=8&&row.every(([a,b])=>a&&b&&clock(a)<clock(b))&&[...row].sort((a,b)=>clock(a[0])-clock(b[0])).every((pair,i,sorted)=>!i||clock(sorted[i-1][1])<=clock(pair[0]))));}
function clock(s){const [h,m,sec=0]=s.split(':').map(Number);return h*3600+m*60+sec;}
