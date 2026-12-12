const form = document.getElementById("builder");
const rules = form.querySelector('[data-prefix="rules"]');
const officials = form.querySelector('[data-prefix="officials"]');
const groupPlan = JSON.parse(document.getElementById("initial-groups").textContent);
const labels = {AE:"个人", AET:"混合团体", AES:"双人同步"};
const byId = id => document.getElementById(id);
const field = (row, key) => row.querySelector('[name$="-'+key+'"]');
const rows = section => [...section.querySelector(".rows").children];
const ruleRows = () => rows(rules).filter(r => !field(r,"DELETE").checked && field(r,"name").value);
function addRow(section) {
  const total=field(section,"TOTAL_FORMS");
  section.querySelector(".rows").insertAdjacentHTML("beforeend",section.querySelector("template").innerHTML.replaceAll("__prefix__",total.value));
  total.value=Number(total.value)+1;
  return rows(section).at(-1);
}
form.querySelectorAll(".group .add").forEach(btn=>btn.onclick=()=>addRow(btn.closest(".group")));
function officialOptions(list, selected, change) {
  list.replaceChildren();
  rows(officials).forEach((person,i)=>{
    const name=field(person,"name").value.trim();
    if(!name || field(person,"DELETE").checked)return;
    const key=String(i),label=document.createElement("label"),box=document.createElement("input");
    box.type="checkbox";box.value=key;box.checked=selected.includes(key);
    box.onchange=()=>change([...list.querySelectorAll(":checked")].map(el=>el.value));
    label.append(box,field(person,"position").value+" "+name);list.append(label);
  });
  if(!list.children.length)list.textContent="可在赛事信息中添加仲裁、裁判和技术官员。";
}
function selectedPanel(row) {
  try {
    const ids=JSON.parse(field(row,"panel").value || "[]");
    return Array.isArray(ids)?ids.map(String).sort():[];
  } catch { return []; }
}
function refreshOfficials(row) {
  const binding=field(row,"panel");
  const list=row.querySelector(".panel-options");
  officialOptions(list,selectedPanel(row),ids=>binding.value=JSON.stringify(ids));
  binding.value=JSON.stringify([...list.querySelectorAll(":checked")].map(el=>el.value));
}
function showPersonalConditions(group,matches) {
  const block=document.createElement("fieldset"),legend=document.createElement("legend");
  legend.textContent=group+" · 个人赛共用设置";
  block.append(legend);
  const fields=document.createElement("div");
  fields.className="editFields";
  block.append(fields);
  const differences=[];
  const inputs=[];
  for(const container of matches[0].querySelectorAll("[data-condition]")){
    const key=container.dataset.condition;
    const label=document.createElement("label");
    const title=container.querySelector("label").textContent.replace(/[:：]$/, "");
    const control=field(matches[0],key).cloneNode(false);
    control.removeAttribute("id");control.removeAttribute("name");control.removeAttribute("aria-describedby");
    control.dataset.shared=key;
    const distinct=new Set(matches.map(row=>field(row,key).value));
    const differs=distinct.size>1;
    control.value=differs?"":field(matches[0],key).value;
    if(differs)differences.push(title);
    const sync=()=>{for(const row of matches)field(row,key).value=control.value};
    control.addEventListener("input",sync);control.addEventListener("change",sync);
    label.append(title+(differs?"（原轮次值不同）":""),control);fields.append(label);
    inputs.push([key,control,sync]);
    const errors=new Set(matches.flatMap(row=>[...row.querySelectorAll('[data-condition="'+key+'"] .errorlist li')].map(el=>el.textContent)));
    if(errors.size){const msg=document.createElement("small");msg.setAttribute("role","alert");msg.textContent=[...errors].join("、");label.append(msg)}
  }
  const panels=matches.map(selectedPanel);
  const mixedPanel=new Set(panels.map(ids=>JSON.stringify(ids))).size>1;
  if(mixedPanel)differences.push("执裁人员");
  const panel=document.createElement("div"),heading=document.createElement("strong"),list=document.createElement("div");
  panel.className="officialChoices";list.className="panel-options";
  heading.textContent="技术官员与评分裁判"+(mixedPanel?"（原轮次名单不同）":"");
  const update=ids=>matches.forEach(row=>field(row,"panel").value=JSON.stringify(ids));
  officialOptions(list,mixedPanel?[]:panels[0],update);
  const hint=document.createElement("small");hint.textContent="留空时沿用本场人员名单。";
  panel.append(heading,list,hint);block.append(panel);
  if(differences.length){
    const details=document.createElement("details"),summary=document.createElement("summary");
    summary.textContent="查看各轮原有资料";details.append(summary);
    for(const row of matches){
      const line=document.createElement("p"),use=document.createElement("button");
      const vals=inputs.map(([key])=>field(row,key).value).filter(Boolean);
      const names=selectedPanel(row).map(i=>field(rows(officials)[Number(i)],"name").value);
      line.append([field(row,"name").value,...vals,...(names.length?names:["本场人员名单"])].join(" · ")+" ");
      use.type="button";use.textContent="采用本轮全部资料";
      use.onclick=()=>{
        const values=inputs.map(([key])=>field(row,key).value),ids=selectedPanel(row);
        inputs.forEach(([,control,sync],i)=>{control.value=values[i];sync()});
        update(ids);showGroups();
      };
      line.append(use);details.append(line);
    }
    block.append(details);
  }
  byId("shared-conditions").append(block);
}
function caption(row) {
  return [labels[field(row,"discipline").value],field(row,"group").value,field(row,"name").value].join(" · ");
}
function showGroups() {
  const list=byId("groups");list.replaceChildren();
  groupPlan.forEach(([d,g],i)=>{
    const matches=ruleRows().filter(r=>field(r,"discipline").value===d && field(r,"group").value===g);
    const item=document.createElement("li");item.textContent=labels[d]+" · "+g+"　"+matches.length+" 轮　";
    const button=document.createElement("button");button.type="button";button.textContent="移除此项";
    button.disabled=matches.some(r=>field(r,"DELETE").disabled);
    button.onclick=()=>{matches.forEach(r=>{field(r,"DELETE").checked=true;r.hidden=true});groupPlan.splice(i,1);showGroups()};
    item.append(button);list.append(item);
  });
  form.elements.group_plan.value=JSON.stringify(groupPlan);
  rows(rules).forEach(r=>{
    r.hidden=field(r,"DELETE").checked || !field(r,"name").value && !r.querySelector(".errorlist");
    r.querySelector("legend").textContent=caption(r);refreshOfficials(r);
    r.querySelector(".roundConditions").hidden=field(r,"discipline").value==="AE";
    if(r.querySelector(".ruleOptions .errorlist"))r.querySelector(".ruleOptions").open=true;
  });
  byId("shared-conditions").replaceChildren();
  const personal=new Map();
  for(const row of ruleRows()){
    if(field(row,"discipline").value!=="AE")continue;
    const group=field(row,"group").value;
    if(!personal.has(group))personal.set(group,[]);
    personal.get(group).push(row);
  }
  for(const [group,matches] of personal)showPersonalConditions(group,matches);
}
rules.addEventListener("change",e=>{
  if(e.target.closest(".scheduleRound") && /-(discipline|group|DELETE)$/.test(e.target.name))showGroups();
});
const kind=byId("kind"),sex=byId("sex");
kind.onchange=()=>{
  sex.replaceChildren(...(kind.value==="AET"?["混合"]:["男子","女子"]).map(x=>new Option(x,x)));
  sex.disabled=kind.value==="AET";
};
function updateCounts(){
  const pre=Number(byId("preCount").value);
  byId("preMode").disabled=pre<2;
  byId("repeatQualified").disabled=pre<2 || byId("preMode").value!=="each";
  byId("preQuota").disabled=pre===0;
  byId("finalQuota").disabled=Number(byId("finalCount").value)<2;
}
byId("preMode").onchange=updateCounts;
byId("preCount").oninput=byId("finalCount").oninput=updateCounts;
byId("addGroup").onclick=()=>{
  const discipline=kind.value,group=sex.value+byId("age").value;
  const pre=Number(byId("preCount").value),final=Number(byId("finalCount").value);
  const preQuota=Number(byId("preQuota").value),finalQuota=Number(byId("finalQuota").value);
  const feedback=byId("schedule-feedback");
  for(const id of ["preCount","finalCount","preQuota","finalQuota"]){
    const el=byId(id);if(!el.disabled && (!el.value || !el.reportValidity())){el.focus();return}
  }
  if(ruleRows().some(r=>field(r,"discipline").value===discipline && field(r,"group").value===group)){
    feedback.textContent="此项目组别已有赛程，可在下方修改轮次，或移除此项后重新生成。";FormFeedback.show(feedback.textContent,byId("addGroup"));return;
  }
  const phase=(label,i,n)=>n===1?label:label+"第"+i+"轮";
  const each=byId("preMode").value==="each";
  function round(values){
    const row=rows(rules).find(r=>!field(r,"name").value && !field(r,"DELETE").checked) || addRow(rules);
    for(const [key,value] of Object.entries({discipline,group,basis:"本场竞赛规程",precision:discipline==="AES"?"full":"",domestic_roster:discipline!=="AE",...values})){
      const input=field(row,key);
      if(input.type==="checkbox")input.checked=value;else input.value=value;
    }
  }
  const best=pre>0 && byId("preMode").value==="best";
  if(best)round({name:"预赛",jumps:pre,aggregation:"best",quota:preQuota,next_phase:phase("决赛",1,final)});
  for(let i=1;!best && i<=pre;i++){
    const more=i<pre,following=phase("预赛",i+1,pre),passAll=!each && more;
    round({name:phase("预赛",i,pre),quota:passAll?0:preQuota,all_advance:passAll,
      next_phase:passAll?following:phase("决赛",1,final),repechage:each && more?following:"",
      repeat_qualified:each && more && byId("repeatQualified").value==="all",carry_score:!each && i>1});
  }
  for(let i=1;i<=final;i++)round({name:phase("决赛",i,final),quota:i<final?finalQuota:0,next_phase:i<final?phase("决赛",i+1,final):""});
  if(!groupPlan.some(([d,g])=>d===discipline && g===group))groupPlan.push([discipline,group]);
  feedback.textContent="";showGroups();
};
function preview(){
  byId("event-summary").textContent=[form.elements.title.value,form.elements.venue.value,[form.elements.date.value,form.elements.end_date.value].filter(Boolean).join(" 至 ")].filter(Boolean).join(" · ");
  const summary=byId("summary");summary.replaceChildren();
  for(const row of ruleRows()){
    const v=key=>field(row,key).value, item=document.createElement("li");
    const route=field(row,"all_advance").checked?"全员进入 "+v("next_phase"):Number(v("quota"))?"前 "+v("quota")+" 进入 "+v("next_phase"):"最终排名";
    item.textContent=[caption(row),field(row,"carry_score").checked?"累计前轮成绩":"",route,v("repechage")?(field(row,"repeat_qualified").checked?"全员继续参加 ":"其余进入 ")+v("repechage"):"",v("start_time").replace("T"," ")].filter(Boolean).join("　");summary.append(item);
  }
}
function displayStep(step){
  form.elements.wizard_step.value=step;
  form.querySelectorAll("[data-step]").forEach((b,i)=>{b.classList.toggle("on",i===step);b.setAttribute("aria-current",i===step?"step":"false")});
  form.querySelectorAll("[data-panel]").forEach(el=>el.hidden=Number(el.dataset.panel)!==step);
  byId("back").hidden=step===0;byId("forward").hidden=step===2;byId("finish").hidden=step!==2;
  if(step===1)showGroups();
  if(step===2)preview();
}
form.querySelectorAll("[data-step]").forEach((b,i)=>b.onclick=()=>displayStep(i));
byId("back").onclick=()=>displayStep(Number(form.elements.wizard_step.value)-1);
byId("forward").onclick=()=>{
  const step=Number(form.elements.wizard_step.value);
  if(step===1 && !ruleRows().length){
    byId("schedule-feedback").textContent="请先设置本项赛制并生成轮次。";FormFeedback.show(byId("schedule-feedback").textContent,byId("addGroup"));return;
  }
  displayStep(step+1);
};
if(form.dataset.kind){
  kind.value=form.dataset.kind; kind.onchange(); kind.disabled=true;
  if(form.dataset.method==="sum")byId("preMode").value="sum";
  if(form.dataset.method==="best")byId("preMode").value="best";
  const measures=form.querySelector('[data-prefix="measures"]');
  if(measures)measures.style.display="none";
}
updateCounts();showGroups();
const invalid=form.querySelector("[data-panel] .errorlist");
displayStep(form.elements.accept?2:invalid?Number(invalid.closest("[data-panel]").dataset.panel):form.querySelector('[role="alert"]')?1:Math.min(2,Math.max(0,Number(form.elements.wizard_step.value)||0)));
