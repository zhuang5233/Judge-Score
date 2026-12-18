const form = document.getElementById("builder");
const rules = form.querySelector('[data-prefix="rules"]');
const managed = form.hasAttribute("data-managed");
const firstStep = managed ? 1 : 0;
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
  const update=ids=>matches.forEach(row=>field(row,"panel").value=JSON.stringify(ids));
  if(officials){
    const panels=matches.map(selectedPanel);
    const mixedPanel=new Set(panels.map(ids=>JSON.stringify(ids))).size>1;
    if(mixedPanel)differences.push("执裁人员");
    const panel=document.createElement("div"),heading=document.createElement("strong"),list=document.createElement("div");
    panel.className="officialChoices";list.className="panel-options";
    heading.textContent="技术官员与评分裁判"+(mixedPanel?"（原轮次名单不同）":"");
    officialOptions(list,mixedPanel?[]:panels[0],update);
    const hint=document.createElement("small");hint.textContent="留空时沿用本场人员名单。";
    panel.append(heading,list,hint);block.append(panel);
  }
  if(differences.length){
    const details=document.createElement("details"),summary=document.createElement("summary");
    summary.textContent="查看各轮原有资料";details.append(summary);
    for(const row of matches){
      const line=document.createElement("p"),use=document.createElement("button");
      const vals=inputs.map(([key])=>field(row,key).value).filter(Boolean);
      if(officials){
        const names=selectedPanel(row).map(i=>field(rows(officials)[Number(i)],"name").value);
        vals.push(...(names.length?names:["本场人员名单"]));
      }
      line.append([field(row,"name").value,...vals].join(" · ")+" ");
      use.type="button";use.textContent="采用本轮全部资料";
      use.onclick=()=>{
        const values=inputs.map(([key])=>field(row,key).value);
        inputs.forEach(([,control,sync],i)=>{control.value=values[i];sync()});
        if(officials)update(selectedPanel(row));
        showGroups();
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
let editing=null;
function scheduleOf(matches){
  const prelims=matches.filter(r=>field(r,"name").value.startsWith("预赛"));
  const finals=matches.filter(r=>!prelims.includes(r));
  const best=prelims.length===1 && Number(field(prelims[0],"jumps").value)>1;
  const cumulative=rounds=>rounds.length>1 && rounds.slice(1).every(r=>field(r,"carry_score").checked);
  const quota=rounds=>rounds.map(r=>field(r,"quota").value).find(n=>Number(n)>0);
  return {preCount:best?Number(field(prelims[0],"jumps").value):prelims.length,
    preMode:best?"best":cumulative(prelims)?"sum":"each",preQuota:quota(prelims),
    repeatQualified:prelims.some(r=>field(r,"repeat_qualified").checked)?"all":"",
    finalCount:finals.length,finalMode:cumulative(finals)?"sum":"each",finalQuota:quota(finals)};
}
function showGroups() {
  const list=byId("groups");list.replaceChildren();
  groupPlan.forEach(([d,g],i)=>{
    const matches=ruleRows().filter(r=>field(r,"discipline").value===d && field(r,"group").value===g);
    const plan=scheduleOf(matches);
    const item=document.createElement("li"),title=document.createElement("strong"),summary=document.createElement("span");
    title.textContent=labels[d]+" · "+g;
    summary.textContent=(plan.preCount?"预赛 "+plan.preCount+" 轮":"无预赛")+" · 决赛 "+plan.finalCount+" 轮";
    const edit=document.createElement("button");edit.type="button";edit.className="btn";
    const current=editing?.index===i;
    edit.textContent=current?"修改中":"修改";
    edit.disabled=!!editing || !matches.length;
    edit.onclick=()=>editGroup(i,matches,scheduleOf(matches));
    item.classList.toggle("editing",current);
    const button=document.createElement("button");button.type="button";button.textContent="移除此项";
    button.disabled=!!editing || matches.some(r=>field(r,"DELETE").disabled);
    button.onclick=()=>{matches.forEach(r=>{field(r,"DELETE").checked=true;r.hidden=true});groupPlan.splice(i,1);showGroups()};
    item.append(title,summary,edit,button);list.append(item);
  });
  form.elements.group_plan.value=JSON.stringify(groupPlan);
  rows(rules).forEach(r=>{
    r.hidden=field(r,"DELETE").checked || !field(r,"name").value && !r.querySelector(".errorlist");
    r.querySelector("legend").textContent=caption(r);
    if(officials)refreshOfficials(r);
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
const age=byId("age"),apply=byId("addGroup"),cancel=byId("cancelGroup");
function updateCounts(){
  const pre=Number(byId("preCount").value),final=Number(byId("finalCount").value);
  byId("preMode").disabled=pre<2;
  byId("repeatQualified").disabled=pre<2 || byId("preMode").value!=="each";
  byId("preQuota").disabled=pre===0;
  byId("finalMode").disabled=final<2;
  byId("finalQuota").disabled=final<2 || byId("finalMode").value==="sum";
}
byId("preMode").onchange=byId("finalMode").onchange=updateCounts;
byId("preCount").oninput=byId("finalCount").oninput=updateCounts;
function fillSchedule(group,plan){
  const prefix=group.startsWith("混合团体")?"混合团体":group.slice(0,2);
  sex.value=prefix.slice(0,2);
  const label=group.slice(prefix.length);
  if(![...age.options].some(o=>o.value===label))age.add(new Option(label,label));
  age.value=label;
  for(const [id,value] of Object.entries(plan))byId(id).value=value ?? byId(id).defaultValue;
  updateCounts();
  return prefix;
}
function showSavedSchedule(){
  const match=groupPlan.find(([d,g])=>d===kind.value && g.startsWith(sex.value));
  if(!match)return;
  const rows=ruleRows().filter(r=>field(r,"discipline").value===kind.value && field(r,"group").value===match[1]);
  if(rows.length)fillSchedule(match[1],scheduleOf(rows));
}
sex.onchange=showSavedSchedule;
function editGroup(index,matches,plan){
  const [discipline,group]=groupPlan[index];
  if(!plan.finalCount || matches.some(r=>!/^(预赛|决赛)(第\d+轮)?$/.test(field(r,"name").value))){
    matches[0].querySelector(".ruleOptions").open=true;
    matches[0].scrollIntoView({block:"center"});
    return;
  }
  const before=Object.fromEntries(Object.keys(plan).map(id=>[id,byId(id).value]));
  editing={index,matches,plan,before,kind:kind.value,sex:sex.value,age:age.value};
  kind.value=discipline;kind.onchange();
  editing.prefix=fillSchedule(group,plan);
  kind.disabled=sex.disabled=true;
  apply.textContent="应用修改";cancel.hidden=false;
  byId("editingGroup").textContent="修改 "+labels[discipline]+" · "+group;
  byId("schedule-feedback").textContent="";
  rules.inert=true;
  showGroups();
  byId("schedule").scrollIntoView({block:"start"});
  byId("preCount").focus({preventScroll:true});
}
function finishEdit(cancelled=false){
  if(editing){
    kind.disabled=!!form.dataset.kind;sex.disabled=kind.value==="AET";
    if(cancelled){
      kind.value=editing.kind;kind.onchange();
      sex.value=editing.sex;age.value=editing.age;
      for(const [id,value] of Object.entries(editing.before))byId(id).value=value;
    }
    editing=null;rules.inert=false;
    apply.textContent="生成本项轮次";cancel.hidden=true;byId("editingGroup").textContent="";
    updateCounts();
  }
  byId("schedule-feedback").textContent="";showGroups();
}
cancel.onclick=()=>finishEdit(true);
function roundPlan(){
  const pre=Number(byId("preCount").value),final=Number(byId("finalCount").value);
  const preQuota=Number(byId("preQuota").value),finalQuota=Number(byId("finalQuota").value);
  const phase=(label,i,n)=>n===1?label:label+"第"+i+"轮";
  const each=byId("preMode").value==="each",sum=byId("finalMode").value==="sum";
  const best=pre>1 && byId("preMode").value==="best";
  const plan=[];
  function round(values){
    plan.push({jumps:1,aggregation:"best",repechage:"",repeat_qualified:false,carry_score:false,all_advance:false,...values});
  }
  if(best)round({name:"预赛",jumps:pre,quota:preQuota,next_phase:phase("决赛",1,final)});
  for(let i=1;!best && i<=pre;i++){
    const more=i<pre,following=phase("预赛",i+1,pre),passAll=!each && more;
    round({name:phase("预赛",i,pre),quota:passAll?0:preQuota,all_advance:passAll,
      next_phase:passAll?following:phase("决赛",1,final),repechage:each && more?following:"",
      repeat_qualified:each && more && byId("repeatQualified").value==="all",carry_score:!each && i>1});
  }
  for(let i=1;i<=final;i++)round({name:phase("决赛",i,final),quota:i<final && !sum?finalQuota:0,
    all_advance:sum && i<final,carry_score:sum && i>1,next_phase:i<final?phase("决赛",i+1,final):""});
  return plan;
}
function writeRound(row,values){
  for(const [key,value] of Object.entries(values)){
    const input=field(row,key);
    if(input.type==="checkbox")input.checked=value;else input.value=value;
  }
}
function applySchedule(discipline,group){
  const previous=editing?editing.matches:[];
  const plan=roundPlan();
  const split=plan.length-Number(byId("finalCount").value);
  const oldSplit=editing?previous.length-editing.plan.finalCount:0;
  const slots=previous.slice(0,Math.min(split,oldSplit)).concat(previous.slice(oldSplit));
  const keep=new Set();
  // Snapshot by phase before reusing form indices, which determine the persisted order.
  const saved=previous.map(r=>Object.fromEntries([...r.querySelectorAll("[name]")].map(input=>
    [input.name.split("-").at(-1),input.type==="checkbox"?input.checked:input.value])
    .filter(([key])=>!["id","event","DELETE"].includes(key))));
  const changed=id=>editing && String(editing.plan[id])!==byId(id).value;
  plan.forEach((values,i)=>{
    const row=slots[i] || rows(rules).find(r=>!field(r,"name").value && !field(r,"DELETE").checked) || addRow(rules);
    keep.add(row);
    const pre=i<split;
    const original=pre?(i<oldSplit?saved[i]:undefined):saved[oldSplit+i-split];
    const defaults={discipline,basis:"本场竞赛规程",precision:discipline==="AES"?"full":"",domestic_roster:discipline!=="AE"};
    const source=original || (pre?saved[oldSplit-1]:saved.at(-1)) || saved[0] || defaults;
    const prefix=pre?"pre":"final";
    if(original && !changed(prefix+"Mode") && !changed(prefix+"Count")){
      const updates={};
      if(changed(prefix+"Quota") && Number(original.quota)>0)updates.quota=values.quota;
      if(pre && changed("repeatQualified") && original.repechage)updates.repeat_qualified=values.repeat_qualified;
      if(pre && changed("finalCount") && original.next_phase.startsWith("决赛"))updates.next_phase=plan[split].name;
      writeRound(row,{...original,...updates,group});
    }else{
      if(original && !changed(prefix+"Mode")){
        if(!changed(prefix+"Quota") && values.quota && Number(original.quota)>0)values.quota=original.quota;
        if(!pre){
          values.jumps=original.jumps;
          values.aggregation=original.aggregation;
        }
      }
      writeRound(row,{...source,...values,group});
    }
  });
  previous.filter(row=>!keep.has(row)).forEach(row=>field(row,"DELETE").checked=true);
}
apply.onclick=()=>{
  const discipline=kind.value,group=(editing?editing.prefix:sex.value)+age.value;
  for(const id of ["preCount","finalCount","preQuota","finalQuota"]){
    const el=byId(id);if(!el.disabled && (!el.value || !el.reportValidity())){el.focus();return}
  }
  if(ruleRows().some(r=>!editing?.matches.includes(r) && field(r,"discipline").value===discipline && field(r,"group").value===group)){
    FormFeedback.show(editing?"该组别已生成，请选择其他组别。":"该组别已生成，请点击下方的「修改」。",age);return;
  }
  applySchedule(discipline,group);
  if(editing)groupPlan[editing.index]=[discipline,group];
  else if(!groupPlan.some(([d,g])=>d===discipline && g===group))groupPlan.push([discipline,group]);
  finishEdit();
};
function pendingEdit(){
  if(!editing)return false;
  FormFeedback.show("请先应用修改或取消本次编辑。",apply);
  return true;
}
form.addEventListener("submit",e=>{if(pendingEdit())e.preventDefault()});
function preview(){
  byId("event-summary").textContent=managed?form.elements.title.value:[form.elements.title.value,form.elements.venue.value,[form.elements.date.value,form.elements.end_date.value].filter(Boolean).join(" 至 ")].filter(Boolean).join(" · ");
  const summary=byId("summary");summary.replaceChildren();
  for(const row of ruleRows()){
    const v=key=>field(row,key).value, item=document.createElement("li");
    const route=field(row,"all_advance").checked?"全员进入 "+v("next_phase"):Number(v("quota"))?"前 "+v("quota")+" 进入 "+v("next_phase"):"最终排名";
    item.textContent=[caption(row),field(row,"carry_score").checked?"累计前轮成绩":"",route,v("repechage")?(field(row,"repeat_qualified").checked?"全员继续参加 ":"其余进入 ")+v("repechage"):"",v("start_time").replace("T"," ")].filter(Boolean).join("　");summary.append(item);
  }
}
function displayStep(step){
  if(step!==1 && pendingEdit())return;
  form.elements.wizard_step.value=step;
  form.querySelectorAll("[data-step]").forEach(b=>{const active=Number(b.dataset.step)===step;b.classList.toggle("on",active);b.setAttribute("aria-current",active?"step":"false")});
  form.querySelectorAll("[data-panel]").forEach(el=>el.hidden=Number(el.dataset.panel)!==step);
  byId("back").hidden=step===firstStep;byId("forward").hidden=step===2;byId("finish").hidden=step!==2;
  if(step===1)showGroups();
  if(step===2)preview();
}
form.querySelectorAll("[data-step]").forEach(b=>b.onclick=()=>displayStep(Number(b.dataset.step)));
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
  const firstSex=groupPlan[0]?.[1].slice(0,2);
  if([...sex.options].some(o=>o.value===firstSex))sex.value=firstSex;
  showSavedSchedule();
}
updateCounts();showGroups();
const invalid=form.querySelector("[data-panel] .errorlist");
displayStep(form.elements.accept?2:invalid?Number(invalid.closest("[data-panel]").dataset.panel):form.querySelector('[role="alert"]')?1:Math.min(2,Math.max(firstStep,Number(form.elements.wizard_step.value)||firstStep)));
