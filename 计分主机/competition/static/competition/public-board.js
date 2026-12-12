const host=document.querySelector('[data-public-feed]');
const board=document.getElementById('publicBoard');
const status=document.getElementById('publicConnection');
const base='/live/'+host.dataset.publicFeed+'/';
let pending=false,wanted=false,connected=false,revision=Number(host.dataset.revision);
async function update(){
  if(pending){wanted=true;return}
  pending=true;
  try{
    do{
      wanted=false;
      const url=new URL(base,location.origin);url.search=location.search;url.searchParams.set('fragment','1');
      const response=await fetch(url,{cache:'no-store'});if(!response.ok)throw Error('成绩暂不可用');
      const html=await response.text();
      const queue=board.querySelector('.casterQueue'),scroll=queue?.scrollTop;
      const jumps=board.querySelector('.publicJumps')?.open;
      board.innerHTML=html;
      revision=Number(board.querySelector('[data-revision]').dataset.revision);
      const fresh=board.querySelector('.casterQueue');if(fresh && scroll!==undefined)fresh.scrollTop=scroll;
      if(jumps && board.querySelector('.publicJumps'))board.querySelector('.publicJumps').open=true;
    }while(wanted);
  }catch{status.textContent='连接中断，保留最后成绩'}
  finally{pending=false}
}
const feed=new EventSource(base+'events/');
feed.onopen=()=>{connected=true;status.textContent='已连接'};
feed.onmessage=event=>{
 const packet=JSON.parse(event.data);
 if(packet.revision!==revision){update();return}
 const sync=board.querySelector('[data-received]');if(!sync)return;
 sync.dataset.received=packet.received_at;sync.dataset.publishing=packet.publishing?'1':'0';
 sync.querySelector('time').textContent='最后同步 '+new Date(packet.received_at).toLocaleString('zh-CN');
 sync.firstElementChild.textContent=packet.publishing?'实时更新':'已停止更新';
};
feed.onerror=()=>{connected=false;status.textContent='连接中断，正在重连'};
setInterval(()=>{
 const sync=board.querySelector('[data-received]');if(!sync)return;
 const age=Date.now()-Date.parse(sync.dataset.received);
 if(sync.dataset.publishing==='1' && age>30000)sync.firstElementChild.textContent='同步中断，显示最后同步成绩';
 if(!connected)status.textContent='连接中断，正在重连';
},5000);
host.addEventListener('change',event=>{if(event.target.matches('.publicSelect select'))event.target.form.requestSubmit()});
