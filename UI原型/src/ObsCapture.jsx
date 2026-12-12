import React,{useEffect,useState} from "react";

import {ClipDirectory} from "./ClipDirectory";

export function ObsCapture({meta,recording,cameraBusy,disabled,send,onStatus,latestClip}){
  const [status,setStatus]=useState(null),[file,setFile]=useState(""),[start,setStart]=useState("0"),[length,setLength]=useState("10");
  useEffect(()=>{
    let live=true,timer;
    async function poll(){
      try{
        const res=await fetch("/scoring-replay/obs-status?event="+encodeURIComponent(meta.event),{cache:"no-store"});
        if(!res.ok)throw Error();
        const value=await res.json();
        if(live){setStatus(value);onStatus(value)}
      }catch{if(live){setStatus(null);onStatus(null)}}
      if(live)timer=setTimeout(poll,2000);
    }
    poll();
    return ()=>{live=false;clearTimeout(timer)};
  },[meta.event,onStatus]);
  const current=status?.files.includes(file)?file:status?.files[0]||"";
  const activated=Number(meta.activated),fileTime=status?.starts?.[current];
  const offset=activated && fileTime && activated>=fileTime?activated-fileTime:null;
  const history=meta.history==="1";
  const saving=recording?.status==="正在保存";
  return <div className="replayTools">
    {!status?.connected && <button type="button" disabled={disabled} onClick={()=>send("obs-open",{})}>启动本场 OBS</button>}
    {(!history || recording) && <>
      <span>{recording?.label || meta.label || "等待登记出场"}</span>
      <button type="button" className="btn primary"
        disabled={disabled || (recording ? saving : cameraBusy || !status?.streaming || !meta.attempt)}
        onClick={()=>recording ? send("stop",{id:recording.id}) : send("obs-start",{meta})}>
        {saving ? "正在保存…" : recording ? "保存" : "录制"}
      </button>
    </>}
    {!recording && latestClip && <button type="button" disabled={disabled} onClick={()=>send("replay",{id:latestClip.id})}>回放本跳</button>}
    {status?.saveDirectory && <ClipDirectory key={meta.event + (recording ? "-recording" : "-idle")} event={meta.event}
      directory={status.saveDirectory} disabled={disabled || !!recording}
      onChange={saveDirectory=>setStatus(previous=>({...previous,saveDirectory}))}/>}
    {history && !recording && <>    <details><summary>从 OBS 原片补取本跳</summary><p>{meta.label}</p>
      {activated>0 && <p>本跳激活于 {new Date(activated*1000).toLocaleTimeString("zh-CN")}</p>}
      <form onSubmit={e=>{e.preventDefault();send("obs-extract",{meta,file:current,start:Number(start),length:Number(length)})}}>
        <label>本场原片<select value={current} onChange={e=>setFile(e.target.value)}>{(status?.files||[]).map(f=><option key={f}>{f}</option>)}</select></label>
        <label>原片起点（秒）<input type="number" min="0" step="0.01" required value={start} onChange={e=>setStart(e.target.value)}/></label>
        {offset!=null && <button type="button" onClick={()=>setStart(String(Math.max(0,offset-5)))}>定位到激活前 5 秒（估算）</button>}
        <label>片长（秒）<input type="number" min="0.1" step="0.01" max="600" required value={length} onChange={e=>setLength(e.target.value)}/></label>
        <button disabled={disabled||!current||!meta.attempt}>提取并登记至本跳</button>
      </form></details></>}</div>;
}
