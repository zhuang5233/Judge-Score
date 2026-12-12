(() => {
  const pending=new WeakSet();
  let serial=0;
  function dialog(title,content,focus,preview=false){
    const box=document.createElement('dialog');box.className=preview?'formFeedback formPreview':'formFeedback';
    const heading=document.createElement('h2'),body=document.createElement('div'),close=document.createElement('button');
    heading.id='feedback-'+(++serial);heading.textContent=title;box.setAttribute('aria-labelledby',heading.id);
    body.className='feedbackBody';body.id=heading.id+'-message';if(!preview)box.setAttribute('aria-describedby',body.id);
    if(typeof content==='string')body.textContent=content;else body.append(content);
    close.type='button';close.className='btn primary';close.textContent=preview?'关闭预览':'返回修改';
    close.addEventListener('click',()=>box.close());
    box.addEventListener('close',()=>{box.remove();if(focus?.isConnected)focus.focus()},{once:true});
    box.append(heading,body,close);document.body.append(box);box.showModal();close.focus();
  }
  function show(message,focus=document.activeElement){dialog('操作未完成',message,focus)}
  function messages(doc){
    return [...new Set([...doc.querySelectorAll('.errorlist li,p.errorlist,[role=alert]')].map(node=>{
      const text=node.textContent.trim();if(!text)return '';
      const label=node.closest('div')?.querySelector(':scope>label');
      return label?label.textContent.trim().replace(/[:：]$/,'')+'：'+text:text;
    }).filter(Boolean))].join('\n');
  }
  async function responseError(response){
    const type=response.headers.get('content-type');
    if(type?.includes('application/json')){const value=await response.json();return value.error||value.message||'操作未完成，请核对填写内容'}
    const text=await response.text();
    if(!/<(?:!doctype|html|body|head)\b/i.test(text))return text.trim()||'操作未完成（'+response.status+'）';
    const doc=new DOMParser().parseFromString(text,'text/html'),details=messages(doc);
    if(details)return details;
    if(response.status===403)return '权限或页面验证未通过，请重新登录或刷新后重试。当前输入已保留。';
    return '操作未完成（'+response.status+'），当前输入已保留，请核对后重试。';
  }
  async function submit(form,submitter){
    if(pending.has(form))return;
    const action=new URL(submitter?.getAttribute('formaction')||form.action,location.href);
    if(action.origin!==location.origin)throw Error('表单地址不属于当前计分主机');
    const data=new FormData(form);if(submitter?.name)data.append(submitter.name,submitter.value);
    pending.add(form);if(submitter)submitter.disabled=true;
    form.setAttribute('aria-busy','true');
    try{
      const response=await fetch(action,{method:'POST',body:data,credentials:'same-origin'});
      if(!response.ok){show(await responseError(response),submitter);return false}
      const type=response.headers.get('content-type'),disposition=response.headers.get('content-disposition');
      if(disposition?.includes('attachment')||type?.includes('application/pdf')){
        const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
        const encoded=disposition?.match(/filename\*=utf-8''([^;]+)/i),plain=disposition?.match(/filename="([^"]+)"/i);
        link.href=url;link.download=encoded?decodeURIComponent(encoded[1]):plain?plain[1]:'下载文件';link.click();setTimeout(()=>URL.revokeObjectURL(url),60000);return;
      }
      if(!type?.includes('text/html'))throw Error('主机未返回页面，当前输入已保留，请核对保存结果');
      const doc=new DOMParser().parseFromString(await response.text(),'text/html'),error=messages(doc);
      if(error){
        // A new event's invalid form may already have received a saved draft address.
        const draft=doc.querySelector('#builder[action^="/setup/draft/"]');
        if(form.id==='builder'&&draft){form.action=draft.getAttribute('action');form.elements.revision.value=draft.elements.revision.value}
        const consent=doc.querySelector('[name=accept]');
        if(form.id==='builder'&&consent&&!doc.querySelector('.errorlist li')){
          const section=doc.querySelector('[data-panel="2"]'),content=document.createElement('div'),confirm=document.createElement('button');
          content.append(section.querySelector('table').cloneNode(true));confirm.type='button';confirm.className='btn primary';confirm.textContent='确认保存';
          confirm.onclick=()=>{let input=form.elements.accept;if(!input){input=document.createElement('input');input.type='hidden';input.name='accept';form.append(input)}input.value=consent.value;confirm.closest('dialog').close();form.requestSubmit(submitter)};
          content.append(confirm);dialog('核对规则变更',content,submitter,true);return;
        }
        show(error,submitter);return false;
      }
      if(doc.querySelector('.hostLogin')&&!form.closest('.hostLogin')){show('登录或岗位状态已变化，当前输入已保留，请重新进入原岗位。',submitter);return false}
      if(response.redirected){location.assign(response.url);return true}
      const preview=doc.querySelector('[data-form-preview]');
      if(preview){
        for(const inner of preview.querySelectorAll('form'))inner.action=new URL(inner.getAttribute('action')||response.url,response.url).href;
        for(const link of preview.querySelectorAll('a[href]'))link.href=new URL(link.getAttribute('href'),response.url).href;
        preview.querySelectorAll('script').forEach(script=>script.remove());
        dialog(doc.title,preview,submitter,true);return;
      }
      throw Error('当前输入已保留，请刷新后核对保存结果');
    }catch(error){show(error instanceof TypeError?'连接中断，当前输入已保留，请核对保存结果后重试。':error.message,submitter);return false}
    finally{pending.delete(form);form.removeAttribute('aria-busy');if(submitter)submitter.disabled=false}
  }
  window.FormFeedback={show,responseError,submit};
  window.addEventListener('submit',event=>{
    if(event.defaultPrevented||event.target.method!=='post')return;
    if(new URL(event.target.action).origin!==location.origin)return;
    event.preventDefault();submit(event.target,event.submitter);
  });
  let validationForm=null,invalid=[];
  document.addEventListener('click',event=>{validationForm=event.target.closest('button,input[type=submit]')?.form||null},true);
  document.addEventListener('keydown',event=>{if(event.key==='Enter')validationForm=event.target.form},true);
  document.addEventListener('invalid',event=>{
    const field=event.target;if(field.form!==validationForm)return;
    event.preventDefault();invalid.push(field);
    if(invalid.length!==1)return;
    queueMicrotask(()=>{
      const fields=invalid;invalid=[];validationForm=null;
      const lines=fields.map(input=>{
        const label=input.getAttribute('aria-label')||input.labels?.[0]?.textContent.trim()||input.name;
        return input.validity.valueMissing?'请填写'+label:label+'：'+input.validationMessage;
      });
      show([...new Set(lines)].join('\n'),fields[0]);
    });
  },true);
})();
