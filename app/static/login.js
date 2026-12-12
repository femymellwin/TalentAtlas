'use strict';
const form=document.querySelector('#login-form');
form.addEventListener('submit', async(event)=>{
  event.preventDefault(); const button=form.querySelector('button[type=submit]'), error=document.querySelector('#login-error');
  button.disabled=true; error.hidden=true;
  try{
    const response=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(form))),credentials:'same-origin'});
    const data=await response.json();
    if(!response.ok) throw new Error(typeof data.detail==='string'?data.detail:'Please review the sign-in fields.');
    window.atlasNavigate(data.redirect);
  }catch(e){error.textContent=e.message;error.hidden=false;form.querySelector('[name=password]').value='';}
  finally{button.disabled=false;}
});
