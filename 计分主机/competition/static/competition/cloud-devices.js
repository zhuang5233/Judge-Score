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
   entry.innerHTML=state.entry_html;entry.dataset.url=state.public_url;renderQr();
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
