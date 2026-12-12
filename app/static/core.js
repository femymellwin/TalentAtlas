'use strict';
export const ctx=JSON.parse(document.querySelector('#boot').textContent);
export const state={ref:null,filters:{},selection:new Set(),candidate:null};
export const $=(selector,root=document)=>root.querySelector(selector);
export const $$=(selector,root=document)=>[...root.querySelectorAll(selector)];
export const esc=(value)=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',search:'M21 21l-5-5 M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0',upload:'M12 16V3 m-5 5 5-5 5 5 M4 15v5h16v-5',layers:'M12 3 2 8l10 5 10-5-10-5 M2 12l10 5 10-5 M2 16l10 5 10-5',briefcase:'M3 7h18v14H3z M8 7V3h8v4 M3 12l9 3 9-3 M10 14h4',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 6v6l4 2',chart:'M3 3v18h18 M7 17v-6 M12 17V7 M17 17V4',bookmark:'M5 3h14v19l-7-5-7 5z',settings:'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M9 3h6l1 3 3 1 2 5-2 5-3 1-1 3H9l-1-3-3-1-2-5 2-5 3-1z',shield:'M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6z M8 12l3 3 5-6',lock:'M5 10h14v11H5z M8 10V6a4 4 0 0 1 8 0v4',menu:'M3 6h18 M3 12h18 M3 18h18',bell:'M18 8a6 6 0 0 0-12 0c0 8-3 8-3 10h18c0-2-3-2-3-10 M10 22h4',logout:'M9 3H3v18h6 M10 12h12 m-5-5 5 5-5 5',users:'M15 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M3 21v-3c0-4 16-4 16 0v3 M17 3a4 4 0 0 1 0 8 M20 15c3 0 3 4 3 6',file:'M4 2h10l6 6v14H4z M14 2v6h6 M8 12h8 M8 16h8',sparkles:'M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z M20 2v4 M18 4h4',plus:'M12 5v14 M5 12h14',arrow:'M4 12h16 m-6-6 6 6-6 6',pin:'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0',mail:'M2 4h20v16H2z M2 4l10 8L22 4',phone:'M6 2l4 6-3 3 6 6 3-3 6 4c-4 10-24-10-16-16',filter:'M3 4h18l-7 8v8l-4-2v-6z',download:'M12 3v13 m-5-5 5 5 5-5 M4 16v5h16v-5',check:'M4 12l5 5L20 6',edit:'M15 4l5 5 M3 21l1-6L17 2l5 5L9 20z',calendar:'M3 5h18v17H3z M3 10h18 M7 2v6 M17 2v6',trash:'M3 6h18 M5 6l1 15h12l1-15 M9 6V3h6v3 M9 10v7 M15 10v7',chevron:'m9 5 7 7-7 7',heart:'M12 21S1 14 1 7a5 5 0 0 1 11-3A5 5 0 0 1 23 7c0 7-11 14-11 14',refresh:'M20 7V2l-4 4 M20 7h-5 M4 17v5l4-4 M4 17h5 M20 7a9 9 0 0 0-16 3 M4 17a9 9 0 0 0 16-3',eye:'M1 12s4-8 11-8 11 8 11 8-4 8-11 8S1 12 1 12 M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0',list:'M8 5h13 M8 12h13 M8 19h13 M3 5h.1 M3 12h.1 M3 19h.1'};
export function icon(name){return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]||paths.grid}"/></svg>`;}
export function icons(root=document){$$('[data-icon]',root).forEach(e=>e.innerHTML=icon(e.dataset.icon));}
export const writer=()=>ctx.user.role!=='viewer';
export const isAdmin=()=>ctx.user.role==='admin';
export const fmt=(value)=>Number(value||0).toLocaleString();
export const pretty=(s)=>String(s??'').replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());
export const initials=(name)=>String(name||'?').trim().split(/\s+/).slice(0,2).map(x=>x[0]).join('').toUpperCase();
export function date(value,withTime=false){if(!value)return 'Not recorded';const d=new Date(value.length===10?`${value}T12:00:00`:value);return Number.isNaN(+d)?'Invalid date':new Intl.DateTimeFormat(undefined,{day:'numeric',month:'short',year:withTime?'numeric':undefined,...(withTime?{hour:'2-digit',minute:'2-digit'}:{})}).format(d);}
export function age(value){if(!value)return 'No resume';const days=Math.floor((Date.now()-new Date(value))/86400000);return days<1?'Today':days===1?'Yesterday':`${days} days ago`;}
export const badge=(label,tone='')=>`<span class="badge ${esc(tone||({'new':'green','screening':'orange','interview':'purple','hired':'green','failed':'red','quarantined':'red','ready':'green','queued':'orange','shortlisted':'green','not_interested':'red'}[label]||''))}">${esc(pretty(label))}</span>`;
export const button=(text,action='',name='',cls='')=>`<button class="button ${esc(cls)}" ${action?`data-action="${esc(action)}"`:''}>${name?icon(name):''}${esc(text)}</button>`;
export const linkButton=(text,href,name='',cls='')=>`<a class="button ${esc(cls)}" href="${esc(href)}">${name?icon(name):''}${esc(text)}</a>`;
export const empty=(title,text='',action='')=>`<div class="empty">${icon('search')}<h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;
export const head=(title,description,actions='',eyebrow='')=>`<div class="page-head"><div>${eyebrow?`<div class="eyebrow">${esc(eyebrow)}</div>`:''}<h1>${esc(title)}</h1><p>${esc(description)}</p></div><div class="head-actions">${actions}</div></div>`;
export const panelHead=(title,sub='',action='')=>`<div class="panel-header"><div><h2>${esc(title)}</h2>${sub?`<p>${esc(sub)}</p>`:''}</div>${action}</div>`;
export const opts=(items,value='',blank='Any')=>`${blank!==null?`<option value="">${esc(blank)}</option>`:''}${items.map(x=>{const v=typeof x==='string'?x:(x.value??x.id??x.code);const label=typeof x==='string'?pretty(x):(x.label??x.name);return `<option value="${esc(v)}" ${String(v)===String(value??'')?'selected':''}>${esc(label)}</option>`;}).join('')}`;
export function field(label,name,value='',options={}){
 const {type='text',placeholder='',required=false,min,max,step,full=false,help='',items,blank='Select...',rows=4,number=false,autocomplete='off'}=options;
 const attrs=`name="${esc(name)}" ${required?'required':''} ${number||type==='number'?'data-number':''} ${min!==undefined?`min="${esc(min)}"`:''} ${max!==undefined?`max="${esc(max)}"`:''} ${step?`step="${esc(step)}"`:''}`;
 let input=items?`<select ${attrs}>${opts(items,value,blank)}</select>`:type==='textarea'?`<textarea ${attrs} rows="${rows}" placeholder="${esc(placeholder)}">${esc(value)}</textarea>`:`<input type="${esc(type)}" ${attrs} value="${esc(value)}" placeholder="${esc(placeholder)}" autocomplete="${esc(autocomplete)}">`;
 return `<label class="field ${full?'full':''}"><span>${esc(label)}${help?`<small>${esc(help)}</small>`:''}</span>${input}</label>`;
}
export const checkbox=(label,name,checked=false)=>`<label class="checkbox-field"><input type="checkbox" name="${esc(name)}" ${checked?'checked':''}>${esc(label)}</label>`;
export function collect(form){
 const data={};for(const e of $$('[name]',form)){
  if(e.disabled||e.type==='submit'||e.type==='file')continue;
  let v=e.type==='checkbox'?e.checked:e.value.trim();
  if(e.hasAttribute('data-number'))v=v===''?null:Number(v);
  if(e.type==='date'||e.type==='datetime-local')v=v||null;
  if(e.dataset.list!==undefined)v=v?v.split(',').map(x=>x.trim()).filter(Boolean):[];
  if(e.dataset.json!==undefined)v=v?JSON.parse(v):[];
  data[e.name]=v;
 }return data;
}
export async function api(path,options={}){
 const headers=new Headers(options.headers||{});headers.set('X-CSRF-TOKEN',ctx.csrf);
 if(options.body&&!(options.body instanceof FormData)){headers.set('Content-Type','application/json');options.body=JSON.stringify(options.body);}
 const response=await fetch('/api'+path,{...options,headers,credentials:'same-origin'});
 if(response.status===401){window.atlasNavigate('/login');throw new Error('Your session has expired.');}
 if(response.status===428&&ctx.page!=='security'){window.atlasNavigate('/security');throw new Error('Complete account security setup.');}
 const data=await response.json().catch(()=>({}));
 if(!response.ok){const detail=data.detail;throw new Error(Array.isArray(detail)?detail.map(e=>`${e.field||'Field'}: ${e.message}`).join('\n'):typeof detail==='string'?detail:'The request could not be completed.');}
 return data;
}
export const post=(path,body={})=>api(path,{method:'POST',body});
export function toast(message,error=false){const e=document.createElement('div');e.className='toast'+(error?' error':'');e.textContent=message;$('#toasts').append(e);setTimeout(()=>e.remove(),error?10000:5000);}
export function on(root,event,selector,callback){root.addEventListener(event,async(e)=>{const target=e.target.closest(selector);if(!target||!root.contains(target))return;try{await callback(e,target);}catch(error){toast(error.message,true);}});}
export function busy(button,callback){return async(...args)=>{button.disabled=true;try{return await callback(...args);}finally{button.disabled=false;}};}
export function dialog(title,html,onSubmit){
 const d=$('#dialog');$('#dialog-title').textContent=title;$('#dialog-body').innerHTML=html;icons(d);
 if(!d.open)d.showModal();
 if(onSubmit){const f=$('form',d);f.addEventListener('submit',async(e)=>{e.preventDefault();const b=$('[type=submit]',f);if(b)b.disabled=true;$('.dialog-error',f)?.remove();try{await onSubmit(collect(f),f,d);}catch(error){const div=document.createElement('div');div.className='form-error dialog-error';div.setAttribute('role','alert');div.textContent=error.message;f.prepend(div);}finally{if(b)b.disabled=false;}});}
 return d;
}
export const closeDialog=()=>$('#dialog').close();
export function formDialog(title,fields,onSubmit,submitLabel='Save'){return dialog(title,`<form>${fields}<div class="form-actions"><button class="button" type="button" data-close-dialog>Cancel</button><button class="button primary" type="submit">${esc(submitLabel)}</button></div></form>`,onSubmit);}
export function confirmDialog(title,message,callback,danger=false){return formDialog(title,`<p>${esc(message)}</p>`,async()=>{await callback();closeDialog();},danger?'Confirm action':'Continue');}
export function bars(items,max=8){const slice=items.slice(0,max),top=Math.max(1,...slice.map(x=>x.count));return slice.length?`<div class="hbar-list">${slice.map(x=>`<div class="hbar-row"><span>${esc(pretty(x.label))}</span><div class="hbar-track"><div class="hbar-fill" style="width:${Math.max(1,x.count/top*100)}%"></div></div><strong>${fmt(x.count)}</strong></div>`).join('')}</div>`:empty('No data yet','Insights appear as you add candidates.');}
export function kpi(label,value,note,ico='users',featured=false,tag=''){return `<article class="kpi ${featured?'featured':''}"><div class="kpi-top">${esc(label)}<span class="kpi-icon">${icon(ico)}</span></div><div class="kpi-value">${esc(value)}</div><div class="kpi-foot">${tag?`<strong>${esc(tag)}</strong>`:''}${esc(note)}</div></article>`;}
export function person(c){return `<div class="person-cell"><span class="avatar tone-${Number(c.id||0)%4}">${esc(initials(c.full_name))}</span><div><a href="/candidates/${Number(c.id)}"><strong>${esc(c.full_name)}</strong></a><small>${esc(c.headline||c.current_title||c.code||'Profile')}</small></div></div>`;}
export function candidateRows(items){return `<div class="table-wrap"><table><thead><tr><th>Candidate</th><th>Location</th><th>Experience</th><th>Availability</th><th>Status</th></tr></thead><tbody>${items.map(c=>`<tr><td>${person(c)}</td><td><span class="location-cell">${icon('pin')}${esc(c.city||'Not recorded')}</span></td><td>${c.experience_years==null?'—':esc(c.experience_years)+' years'}</td><td><span class="availability ${c.notice_days===0?'immediate':''}">${c.notice_days==null?'Not recorded':c.notice_days===0?'Available now':esc(c.notice_days)+' days'}</span></td><td>${badge(c.status)}</td></tr>`).join('')}</tbody></table></div>`;}
export function cityField(label='City',name='city_id',id=null,cityLabel='',full=false){return `<div class="field city-picker ${full?'full':''}"><span>${esc(label)}<small>Search by name</small></span><input type="hidden" name="${esc(name)}" data-number value="${esc(id??'')}"><input type="text" data-city-input="${esc(name)}" value="${esc(cityLabel)}" placeholder="Type a city, e.g. Bangalore" autocomplete="off" role="combobox" aria-expanded="false" aria-autocomplete="list" aria-label="${esc(label)}"><div class="city-results" role="listbox" hidden></div><div class="selected-city">${id?'Location selected':''}</div></div>`;}
export async function bindCities(root,{countryName='country_code',regionName='region_id',exclude=''}={}){
 const country=$(`[name="${countryName}"]`,root),region=$(`[name="${regionName}"]`,root),pickers=$$('.city-picker',root).filter(p=>$('[data-city-input]',p)?.dataset.cityInput!==exclude);
 async function refreshRegions(){if(!region)return;const saved=region.value;region.innerHTML=opts(country?.value?await api('/locations/regions?country_code='+encodeURIComponent(country.value)):[],saved,'All states / regions');}
 await refreshRegions();
 country?.addEventListener('change',async()=>{if(region)region.value='';pickers.forEach(p=>resetCity(p));try{await refreshRegions();}catch(e){toast(e.message,true);}});
 region?.addEventListener('change',()=>pickers.forEach(p=>resetCity(p)));
 function resetCity(p){$('input[type=hidden]',p).value='';$('[data-city-input]',p).value='';$('.selected-city',p).textContent='';$('.city-results',p).hidden=true;}
 for(const p of pickers){
  const input=$('[data-city-input]',p),hidden=$('input[type=hidden]',p),list=$('.city-results',p);let timer,seq=0;
  if(hidden.value&&!input.value){try{const found=await api('/locations/cities?ids='+hidden.value);if(found[0])input.value=found[0].name;}catch(e){toast(e.message,true);}}
  input.addEventListener('input',()=>{hidden.value='';$('.selected-city',p).textContent='Choose a result to save a city.';clearTimeout(timer);const current=++seq;timer=setTimeout(async()=>{
   if(!input.value.trim()){list.hidden=true;return;}const q=new URLSearchParams({q:input.value});if(country?.value)q.set('country_code',country.value);if(region?.value)q.set('region_id',region.value);
   try{const items=await api('/locations/cities?'+q);if(current!==seq)return;list.innerHTML=items.length?items.map(c=>`<button type="button" class="city-option" role="option" data-id="${c.id}" data-name="${esc(c.name)}" data-country="${esc(c.country_code)}" data-region="${c.region_id||''}">${esc(c.name)}<small>${esc(c.region)} &middot; ${esc(c.country_code)}</small></button>`).join(''):'<div class="city-option">No matching city. Ask an administrator to extend location data.</div>';list.hidden=false;input.setAttribute('aria-expanded','true');}catch(e){toast(e.message,true);}
  },220);});
  on(list,'click','[data-id]',async(e,b)=>{hidden.value=b.dataset.id;input.value=b.dataset.name;$('.selected-city',p).textContent='Selected: '+b.dataset.name;list.hidden=true;input.setAttribute('aria-expanded','false');if(country&&!country.value){country.value=b.dataset.country;await refreshRegions();}if(region&&!region.value&&b.dataset.region)region.value=b.dataset.region;hidden.dispatchEvent(new Event('change',{bubbles:true}));});
  input.addEventListener('keydown',e=>{if(e.key==='ArrowDown'){e.preventDefault();$('button',list)?.focus();}if(e.key==='Escape'){list.hidden=true;input.setAttribute('aria-expanded','false');}});
  on(list,'keydown','button',(e,b)=>{const options=$$('button',list),i=options.indexOf(b);if(e.key==='ArrowDown'){e.preventDefault();options[Math.min(i+1,options.length-1)]?.focus();}if(e.key==='ArrowUp'){e.preventDefault();(options[i-1]||input).focus();}if(e.key==='Escape'){list.hidden=true;input.focus();}});
  p.addEventListener('focusout',()=>setTimeout(()=>{if(!p.contains(document.activeElement)){list.hidden=true;input.setAttribute('aria-expanded','false');}},150));
 }
}
export function auditTable(data){return `<div class="table-wrap"><table><thead><tr><th>Time</th><th>Action</th><th>Actor</th><th>Record</th><th>Details</th></tr></thead><tbody>${data.map(a=>`<tr><td>${esc(date(a.created_at,true))}</td><td class="mono">${esc(a.action)}</td><td>${esc(a.actor||a.actor_id||'System')}</td><td>${esc(a.entity_type||a.entity)} #${esc(a.entity_id??'')}</td><td class="break">${esc(JSON.stringify(a.detail||a.details||{}))}</td></tr>`).join('')}</tbody></table></div>`;}
export const content=()=>$('#content');
