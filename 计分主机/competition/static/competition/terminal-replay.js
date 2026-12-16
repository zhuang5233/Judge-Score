(() => {
 const viewer=document.querySelector('[data-replay-viewer]');
 if(viewer){
  const back=viewer.querySelector('[data-replay-return]');
  if(back)back.addEventListener('click',()=>{try{sessionStorage.removeItem(viewer.dataset.storageKey)}catch{}});
  if(viewer.dataset.embedded!=='1'){
   const live=new EventSource(viewer.dataset.prefix+'/live/'+viewer.dataset.round+'/');
   live.addEventListener('switch',event=>{
    const round=Number(event.data);if(!Number.isSafeInteger(round)||round<1)return;
    location.replace(viewer.dataset.prefix+'/round/'+round+'/viewer/');
   });
   live.addEventListener('unpaired',()=>{live.close();location.replace(viewer.dataset.prefix+'/join/')});
  }
 }
 const dialog=document.getElementById('terminalReplay'),link=document.querySelector('[data-replay-open]');
 if(!dialog||!link||typeof dialog.showModal!=='function')return;
 const frame=dialog.querySelector('iframe'),key=dialog.dataset.storageKey;
 let previousFocus=null,closing=false;
 function remember(open){try{if(open)sessionStorage.setItem(key,'1');else sessionStorage.removeItem(key)}catch{}}
 function open(){
  if(dialog.open)return;
  const url=new URL(link.href);url.searchParams.set('embedded','1');
  frame.src=url.href;dialog.showModal();document.documentElement.classList.add('replayActive');remember(true);
 }
 function close(){
  if(closing)return;closing=true;remember(false);dialog.classList.add('closing');
  setTimeout(()=>dialog.close(),matchMedia('(prefers-reduced-motion:reduce)').matches?0:120);
 }
 link.addEventListener('pointerdown',()=>{previousFocus=document.activeElement});
 link.addEventListener('click',event=>{if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;event.preventDefault();open()});
 dialog.querySelector('[data-replay-close]').addEventListener('click',close);
 dialog.addEventListener('cancel',event=>{event.preventDefault();close()});
 dialog.addEventListener('close',()=>{
  remember(false);document.documentElement.classList.remove('replayActive');frame.removeAttribute('src');dialog.classList.remove('closing');closing=false;
  if(previousFocus&&document.contains(previousFocus))previousFocus.focus();
 });
 try{if(sessionStorage.getItem(key)==='1')open()}catch{}
})();
