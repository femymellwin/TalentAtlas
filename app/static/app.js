import {ctx,state,$,icons,api,post,toast,content,empty,esc,on} from './core.js';
import {explorer,candidateForm,detail,bindCandidateActions} from './candidates.js';
import {dashboard,analytics,intake,pools,jobs,reminders,savedSearches,bindPageActions} from './pages.js';
import {administration,auditPage,security,bindAdminActions} from './admin.js';
const routes={dashboard,candidates:explorer,'candidate-form':candidateForm,'candidate-detail':detail,intake,pools,jobs,reminders,analytics,'saved-searches':savedSearches,admin:administration,audit:auditPage,security};
icons();
$('#menu-toggle')?.addEventListener('click',()=>$('#sidebar').classList.toggle('open'));
document.addEventListener('click',e=>{if(!e.target.closest('#sidebar')&&!e.target.closest('#menu-toggle'))$('#sidebar').classList.remove('open');});
$('#logout').addEventListener('click',async()=>{try{await post('/auth/logout');window.atlasNavigate('/login');}catch(e){toast(e.message,true);}});
on(document,'click','[data-close-dialog]',()=>$('#dialog').close());
bindCandidateActions();bindPageActions();bindAdminActions();
try{
 if(ctx.page!=='security'){
  state.ref=await api('/reference');const m=state.ref.settings.geo_manifest||{};
  $('#geography-note').textContent=m.full_geography_loaded?'Geography: Countries States Cities Database - ODbL 1.0':'Starter city coverage - load the full gazetteer for worldwide production use';
 }
 if(!routes[ctx.page])throw new Error('Unknown workspace page.');await routes[ctx.page]();
}catch(error){content().innerHTML=`<section class="panel">${empty('This view could not be loaded',error.message)}<div class="right"><button class="button" id="retry-page">Try again</button></div></section>`;$('#retry-page').addEventListener('click',()=>location.reload());}
