const card=document.querySelector('[data-cloud-event]');
const check=document.getElementById('checkCloud');
check.addEventListener('click',async()=>{
 check.disabled=true;
 const output=document.getElementById('cloudError');output.textContent='正在检查服务器';
 try{
  const response=await fetch('/cloud/check/',{method:'POST',headers:{'X-CSRFToken':document.querySelector('#cloudConfig [name=csrfmiddlewaretoken]').value}});
  const state=await response.json();document.getElementById('cloudConnectionStatus').textContent=state.message;output.textContent=state.ok?'':state.message;if(!state.ok)FormFeedback.show(state.message,check);
 }catch{output.textContent='检查未完成，请确认网络后重试';FormFeedback.show(output.textContent,check)}
 finally{check.disabled=false}
});
async function status(){
 try{
  const response=await fetch('/event/'+card.dataset.cloudEvent+'/public-feed/status/',{cache:'no-store'});
  if(!response.ok)throw Error('无法读取同步状态');
  const state=await response.json();
  document.getElementById('cloudConnectionStatus').textContent=state.connection_error?'连接未通过':state.checked_at?'服务器已验证':'服务器尚未检查';
  document.getElementById('cloudStatus').textContent=state.status;
  document.getElementById('cloudVersion').textContent='云端已确认 '+state.acknowledged+' ／ 本机 '+state.revision;
  document.getElementById('cloudTime').textContent='最后同步 '+(state.synced_at?new Date(state.synced_at).toLocaleString('zh-CN'):'—');
  document.getElementById('cloudError').textContent=state.error;
  const entry=document.getElementById('publicEntry');
  if(entry.dataset.url!==state.public_url){
   entry.innerHTML=state.entry_html;entry.dataset.url=state.public_url;renderQr();graphics('status');
  }
 }catch{document.getElementById('cloudStatus').textContent='主机连接中断'}
 setTimeout(status,3000);
}
function renderQr(){
 const qr=document.getElementById('publicQr');if(qr)new QRCode(qr,{text:qr.dataset.address,width:112,height:112,correctLevel:QRCode.CorrectLevel.M});
}
card.addEventListener('click',async event=>{
 const button=event.target.closest('[data-copy]');if(!button)return;
 const input=document.getElementById(button.dataset.copy);input.focus();input.select();
 try{
  if(navigator.clipboard)await navigator.clipboard.writeText(input.value);
  else if(!document.execCommand('copy'))throw Error('复制失败');
  button.textContent='已复制';
 }catch{button.textContent='已选中，请手动复制'}
});
renderQr();
status();

async function graphics(op){
 const panel=document.getElementById('gfx');
 panel.hidden=!document.getElementById('publicEntry').dataset.url;
 if(panel.hidden)return;
 const buttons=panel.querySelectorAll('[data-gfx]');
 buttons.forEach(b=>b.disabled=true);
 const error=document.getElementById('gfxError');
 try{
  const response=await fetch('/event/'+card.dataset.cloudEvent+'/graphics/',{method:'POST',
   headers:{'X-CSRFToken':card.querySelector('[name=csrfmiddlewaretoken]').value},body:new URLSearchParams({op})});
  const data=await response.json();
  if(!response.ok){error.textContent=data.error;return}
  error.textContent='';
  const links=document.getElementById('gfxLinks');
  links.replaceChildren();
  buttons.forEach(b=>b.hidden=(b.dataset.gfx==='start')===Boolean(data.director));
  for(const [id,label] of [['director','导播控制'],['output','绿幕输出']]){
   if(!data[id])continue;
   const row=document.createElement('div');
   row.className='cloudLinks';
   row.innerHTML='<label>'+label+'<input readonly id="'+id+'"></label><button type="button" class="btn" data-copy="'+id+'">复制地址</button><a class="btn" target="_blank" rel="noreferrer">打开</a>';
   row.querySelector('input').value=data[id];
   row.querySelector('a').href=data[id];
   links.append(row);
  }
 }catch{error.textContent='字幕服务连接失败，请检查网络'}
 finally{buttons.forEach(b=>b.disabled=false)}
}
card.querySelectorAll('[data-gfx]').forEach(b=>b.onclick=()=>{
 if(b.dataset.gfx==='start'||confirm('原有导播和绿幕链接将失效，继续操作？'))graphics(b.dataset.gfx);
});
graphics('status');
