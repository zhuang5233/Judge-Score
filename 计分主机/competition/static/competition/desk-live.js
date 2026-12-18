// Update the scores beside the player. Moving an iframe would restart its WebRTC connection.
function liveDesk(round, cursor, updates) {
  const workspace=document.querySelector(".workspace");
  const dirty=new Set();
  let fetching=false, pending=false, writing=false, wanted=cursor;
  function manual(){
    updates.textContent="本轮已更新，输入已保留。";
    const button=document.createElement("button");
    button.textContent="放弃输入并刷新";button.onclick=()=>{dirty.clear();refresh()};updates.append(button);
  }
  async function refresh(){
    if(writing || workspace.querySelector("#stateDecision[open]"))return;
    if(fetching){pending=true;return}
    if(dirty.size){manual();return}
    fetching=true;
    try{
      do{
        pending=false;
        const address=location.href;
        const response=await fetch(address,{cache:"no-store"});
        if(!response.ok)throw Error("无法读取工作台");
        const doc=new DOMParser().parseFromString(await response.text(),"text/html");
        if(address!==location.href){pending=true;continue}
        if(dirty.size || writing){if(dirty.size)manual();return}
        if(workspace.querySelector("#stateDecision[open]")){pending=true;return}
        const left=".consolePanels";
        const panel=workspace.querySelector(left),newLeft=doc.querySelector(left);
        if(!panel || !newLeft){location.reload();return}
        const queue=panel.querySelector(".startList"),scroll=queue.scrollTop;
        const previous=panel.querySelector(".consoleWork").dataset.active;
        panel.replaceChildren(...newLeft.children);
        const freshQueue=panel.querySelector(".startList");freshQueue.scrollTop=scroll;
        if(previous!==panel.querySelector(".consoleWork").dataset.active){
          const current=freshQueue.querySelector(".onStart");
          if(current){
            const row=current.getBoundingClientRect(),box=freshQueue.getBoundingClientRect();
            if(row.top<box.top)freshQueue.scrollTop-=box.top-row.top;
            else if(row.bottom>box.bottom)freshQueue.scrollTop+=row.bottom-box.bottom;
          }
        }
        const bar=workspace.querySelector(".deskRound"),freshBar=doc.querySelector(".deskRound");
        bar.querySelector(".roundState").replaceWith(freshBar.querySelector(".roundState"));
        window.bindDeclarations?.();
        const frame=document.getElementById("recorder"),other=doc.getElementById("recorder");
        if(!frame && other){
          recordingSummary=undefined;
          workspace.querySelector(".consoleReplay").append(other);
        }else if(frame && !other){
          frame.remove();
          recordingSummary=undefined;
        }else if(frame && other){
          updateRecordingCells();
          const src=new URL(other.src);
          frame.contentWindow.postMessage({type:"current-attempt",meta:Object.fromEntries(src.searchParams)},src.origin);
        }
        cursor=Number(doc.querySelector(".workspace").dataset.cursor);
        updates.textContent="已连接";
      }while(pending || wanted>cursor);
    }catch{updates.textContent="工作台更新失败，请刷新后核对。"}
    finally{fetching=false}
  }
  document.addEventListener("close",event=>{
    if(event.target.id==="stateDecision" && (pending || wanted!==cursor))refresh();
  },true);
  document.addEventListener("input",event=>{
    const form=event.target.form;
    if(!form || !event.target.closest(".consoleWork"))return;
    const changed=[...form.elements].some(field=>{
      if(field instanceof HTMLSelectElement)return [...field.options].some(o=>o.selected!==o.defaultSelected);
      return field.matches("input:not([type=hidden]),textarea") && (field.validity.badInput || field.value!==field.defaultValue);
    });
    if(changed)dirty.add(form);
    else if(dirty.delete(form) && !dirty.size && wanted!==cursor)refresh();
  });
  document.addEventListener("click",event=>{
    const link=event.target.closest("[data-inspect]");
    if(!link)return;
    event.preventDefault();
    if(dirty.size || writing){FormFeedback.show("请先保存当前输入，再选择运动员。",link);return}
    const target=new URL(location.href);
    target.searchParams.set("inspect",link.dataset.inspect);
    history.replaceState(null,"",target);
    refresh();
  });
  watchRound(round, version=>{
    wanted=version;
    if(wanted!==cursor)refresh();
    else updates.textContent="已连接";
  },()=>updates.textContent="主机连接中断，等待重连");
  document.addEventListener("submit",async e=>{
    const form=e.target;
    if(form.method!=="post" || !/^\/(?:attempt\/\d+\/|round\/\d+\/control\/)$/.test(new URL(form.action).pathname))return;
    e.preventDefault();
    if(writing)return;
    const submitter=e.submitter;
    const inspect=new URL(location.href).searchParams.get("inspect");
    if(inspect && form.closest(".consoleWork") && inspect!==workspace.querySelector(".selectedAttempt .queueAthlete")?.dataset.inspect){
      FormFeedback.show("正在切换选手，请核对姓名后再操作。",submitter);
      return;
    }
    if(dirty.size && !dirty.has(form) && !["pause","resume"].includes(submitter?.value)){
      FormFeedback.show("请先保存未提交的修改。",submitter);
      return;
    }
    writing=true;
    const data=new FormData(form);
    if(submitter?.name)data.append(submitter.name,submitter.value);
    if(submitter)submitter.disabled=true;
    try{
      const response=await fetch(form.action,{method:"POST",body:data});
      if(!response.ok){throw Error(await FormFeedback.responseError(response))}
      if(new URL(response.url).pathname!=="/")throw Error("登录已过期，请重新登录");
      const target=new URL(location.href);
      if(["activate","finish","prepare","start"].includes(data.get("op")))target.searchParams.delete("inspect");
      if(target.searchParams.has("replay")){
        target.searchParams.delete("replay");
      }
      history.replaceState(null,"",target);
      form.closest("#stateDecision")?.close();
      dirty.delete(form);
      if(dirty.size && ["pause","resume"].includes(data.get("op"))){
        const doc=new DOMParser().parseFromString(await response.text(),"text/html");
        workspace.querySelector(".roundState").replaceWith(doc.querySelector(".roundState"));
      }
    }catch(err){updates.textContent=err.message;FormFeedback.show(err.message,submitter);return}
    finally{writing=false;if(submitter)submitter.disabled=false}
    await refresh();
  });
}
