import React, {useState} from "react";
import * as XLSX from "xlsx";
import {B, Card, Table, Form, activeGroup, entrants, projects} from "./common";
import {eventKey} from "./EventLibrary";

const individual={"编号":"id","姓名":"name","单位":"unit","性别":"sex","号码布":"bib"};
const team={"队号":"team","报队单位":"owner","位置":"slot","报名编号":"id","号码":"bib","姓名":"name","性别":"sex","实际单位":"unit"};
export function athleteRows(state,p) {
  const group=activeGroup(state,p)?.name || "";
  const key=JSON.stringify([eventKey(state),p,group]);
  const demo=!p && !state.eventId && !group ? state.office.roster || entrants.map(([name,unit,bib],i)=>({id:"AE-"+(100+i),name,unit,bib,sex:"男"})) : [];
  return {key,group,rows:state.office.athletes?.[key] || demo};
}

export function Athletes({state,p,change,toast,dialog,close}) {
  const {key,group,rows}=athleteRows(state,p);
  const columns=p ? team : individual;
  const [query,setQuery]=useState("");
  const [first,setFirst]=useState(1);
  function save(next) {
    change(s=>{s.office.athletes??={};s.office.athletes[key]=next},"更新小项运动员");
  }
  function validate(next) {
    const codes=new Set(),bibs=new Set(),positions=new Set();
    for (const x of next) {
      if (!x.id || !x.name || !x.unit || (p && (!x.team || !x.slot || !x.owner || !x.sex))) throw Error("请补齐运动员资料");
      if (codes.has(x.id) || (x.bib && bibs.has(x.bib))) throw Error("本小项编号或号码布重复");
      if (p && x.slot!=="替补") {
        const pos=JSON.stringify([x.team,x.slot]);
        if (positions.has(pos)) throw Error("队内位置重复");
        positions.add(pos);
      }
      codes.add(x.id);
      if (x.bib) bibs.add(x.bib);
    }
  }
  function edit(row) {
    const fields=Object.entries(columns).map(([label,k])=>[k,label,row?.[k] || "", k==="slot" ? (p===1?["1","2","3","替补"]:["左","右","替补"]) : k==="sex"?["男","女"]:null,k!=="bib" && (p || k!=="sex")]);
    dialog(row?"修改运动员":"添加运动员",<Form fields={fields} submit={v=>{
      const next=row ? rows.map(x=>x===row?v:x) : [...rows,v];
      try{validate(next);save(next);close()}catch(e){toast(e.message)}
    }}/>);
  }
  function template(){
    const wb=XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb,XLSX.utils.aoa_to_sheet([Object.keys(columns)]),"运动员名单");
    XLSX.utils.book_append_sheet(wb,XLSX.utils.aoa_to_sheet([[key]]),"适用小项");
    XLSX.writeFile(wb,(projects[p]+group)+"-运动员导入模板.xlsx");
  }
  async function read(file){
    try{
      const wb=XLSX.read(await file.arrayBuffer(),{type:"array",raw:true});
      if(wb.Sheets["适用小项"]?.A1 && wb.Sheets["适用小项"].A1.v!==key) throw Error("模板属于其他小项");
      const data=XLSX.utils.sheet_to_json(wb.Sheets[wb.SheetNames[0]],{raw:false,defval:""});
      if (!data.length) throw Error("名单为空");
      const incoming=data.map(x=>Object.fromEntries(Object.entries(columns).map(([label,k])=>[k,String(x[label] || "").trim()])));
      validate(incoming);
      const targets=new Map(rows.map(x=>[x.id,x]));
      incoming.forEach(x=>targets.set(x.id,{...targets.get(x.id),...x,bib:x.bib || targets.get(x.id)?.bib || ""}));
      const next=[...targets.values()];validate(next);
      dialog("运动员导入预览",<><Table headers={["编号","姓名","单位","操作"]} rows={incoming.map(x=>[x.id,x.name,x.unit,rows.some(y=>x.id===y.id)?"更新":"新增"])}/><B kind="primary" onClick={()=>{save(next);close()}}>确认整批导入</B></>);
    }catch(e){toast(e.message)}
  }
  function assign(){
    let n=Number(first);
    if(!Number.isInteger(n)||n<1||n>999999)return toast("请填写有效起始号码");
    const used=new Set(rows.map(x=>x.bib));
    save(rows.map(x=>{if(x.bib)return x;while(used.has(String(n)))n++;return {...x,bib:String(n++)}}));
  }
  return <><Card title="导入运动员名单" extra={<B onClick={template}>下载本小项模板</B>}>
    <input aria-label="运动员名单文件" type="file" accept=".xlsx,.csv" onChange={e=>{const file=e.target.files[0];if(file)read(file);e.target.value=""}}/>
  </Card><Card title={(group || projects[p])+" · 运动员"} extra={<B kind="primary" onClick={()=>edit(null)}>添加运动员</B>}>
    <div className="toolbar"><input placeholder="编号、姓名、单位或号码布" value={query} onChange={e=>setQuery(e.target.value)}/><label>起始号码 <input style={{width:"6em"}} type="number" min="1" value={first} onChange={e=>setFirst(e.target.value)}/></label><B onClick={assign}>编排空缺号码布</B></div>
    <Table headers={["编号","姓名","单位",...(p?["队号／位置"]:[]),"号码布","操作"]} rows={rows.filter(x=>[x.name,x.id,x.unit,x.bib].some(v=>v?.includes(query))).map(x=>[x.id,x.name,x.unit,...(p?[x.team+" · "+x.slot]:[]),x.bib || "待编排",<div className="toolbar"><B onClick={()=>edit(x)}>修改</B><B onClick={()=>{if(confirm("从当前小项删除这名运动员？"))save(rows.filter(y=>y!==x))}}>删除</B></div>])}/>
  </Card></>;
}
