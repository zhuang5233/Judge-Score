// Keep other athletes' unsaved rows intact when a single row is submitted.
document.addEventListener("submit",async event=>{
  const form=event.target;
  if(!form.matches(".teamGrid .declarationEdit"))return;
  event.preventDefault();
  const button=form.querySelector("button:not([type=button])");
  const status=form.querySelector('[role="status"]');
  const row=form.closest("tr");
  const data=new FormData(form);
  button.disabled=true;
  async function replaceRow(response,message){
    const page=new DOMParser().parseFromString(await response.text(),"text/html");
    const fresh=page.getElementById(form.id)?.closest("tr");
    if(!fresh){status.hidden=false;status.textContent="请刷新页面获取最新名单";return}
    row.replaceWith(fresh);
    bindDeclarations();
    const feedback=fresh.querySelector('[role="status"]');
    feedback.hidden=false;feedback.textContent=message;
  }
  try{
    const res=await fetch(form.action,{method:"POST",body:data});
    if(res.ok){
      await replaceRow(res,"已保存");
    }else{
      status.hidden=false;
      status.textContent=await FormFeedback.responseError(res);
      FormFeedback.show(status.textContent,button);
      if(res.status===409 && !form.querySelector("[data-reload]")){
        const reload=document.createElement("button");reload.type="button";reload.dataset.reload="";reload.textContent="载入最新资料";
        reload.onclick=()=>location.reload();
        form.append(reload);
      }
    }
  }catch{status.hidden=false;status.textContent="连接中断，当前输入已保留。";FormFeedback.show(status.textContent,button)}
  finally{button.disabled=false}
});
