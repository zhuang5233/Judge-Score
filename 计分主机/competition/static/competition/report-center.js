(() => {
  const form=document.getElementById('reportForm');
  if(!form)return;
  const frame=document.getElementById('reportPreview');
  const status=document.getElementById('reportStatus');
  let objectUrl=null;
  let busy=false;
  const print=document.getElementById('reportPrint');
  function invalidate(){
    frame.onload=null;
    print.disabled=true;
  }
  print.disabled=frame.getAttribute('src')==='about:blank';
  form.addEventListener('input',event=>{
    if(!event.target.matches('[name=doc],.reportOrder'))return;
    invalidate();
    status.textContent='选择已变更，请重新预览';
    for(const row of form.querySelectorAll('.reportItem'))row.classList.toggle('current',!!row.querySelector('[name=doc]:checked'));
  });
  for(const link of form.querySelectorAll('.reportHistory a'))link.addEventListener('click',event=>{
    event.preventDefault();
    if(busy)return;
    invalidate();
    status.textContent='历史文件 · '+link.textContent;
    frame.src=link.href;
    frame.onload=()=>{print.disabled=false};
  });
  document.getElementById('reportRefresh').addEventListener('click',()=>location.reload());
  for(const link of form.querySelectorAll('[data-report]'))link.addEventListener('click',event=>{
    event.preventDefault();
    if(busy)return;
    for(const input of form.querySelectorAll('[name=doc]'))input.checked=input.value===link.dataset.report;
    for(const row of form.querySelectorAll('.reportItem'))row.classList.toggle('current',row.contains(link));
    form.requestSubmit(document.getElementById('reportPreviewButton'));
  });
  form.addEventListener('submit',async event=>{
    event.preventDefault();if(busy)return;
    status.dataset.error='false';
    if(!form.querySelector('[name=doc]:checked')){status.textContent='请先勾选表单';FormFeedback.show(status.textContent,event.submitter);return;}
    const data=new FormData(form);data.set('op',event.submitter?.value || 'preview');
    invalidate();
    busy=true;status.textContent='正在生成';
    const buttons=[...form.querySelectorAll('button[type=submit],button[name=op],#reportPreviewButton')];
    const inputs=[...form.querySelectorAll('[name=doc]:enabled,.reportOrder:enabled')];
    buttons.push(...inputs);
    buttons.forEach(button=>button.disabled=true);
    try{
      const response=await fetch(form.action,{method:'POST',body:data});
      if(!response.ok)throw new Error(await FormFeedback.responseError(response));
      if(!response.headers.get('content-type')?.includes('application/pdf'))throw new Error('返回内容不是 PDF，请刷新后重试');
      const blob=await response.blob();const previous=objectUrl;objectUrl=URL.createObjectURL(blob);
      frame.onload=()=>{print.disabled=false};
      frame.src=objectUrl;
      if(previous)URL.revokeObjectURL(previous);
      if(data.get('op')==='publish'){
        const disposition=response.headers.get('content-disposition');
        const encoded=disposition?.match(/filename\*=utf-8''([^;]+)/i);
        const plain=disposition?.match(/filename="([^"]+)"/i);
        const download=document.createElement('a');
        download.download=encoded?decodeURIComponent(encoded[1]):plain?plain[1]:'成绩册.pdf';
        download.href=objectUrl;
        download.click();
        status.textContent='正式文件已生成'+(data.get('directory')?.trim()?'，已保存到主机目录':'');
      }else status.textContent='预览已更新';
    }catch(error){status.dataset.error='true';status.textContent=error.message;FormFeedback.show(error.message,event.submitter);}
    finally{busy=false;buttons.forEach(button=>button.disabled=false);}
  });
  document.getElementById('reportPrint').addEventListener('click',()=>{
    try{frame.contentWindow.focus();frame.contentWindow.print();}
    catch{status.textContent='请使用 PDF 预览工具栏的打印按钮';}
  });
  window.addEventListener('pagehide',()=>{if(objectUrl)URL.revokeObjectURL(objectUrl);});
})();
