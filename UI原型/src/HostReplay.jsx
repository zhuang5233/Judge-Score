import React, {useEffect,useState} from "react";
import {ReplayPanel, useReplay} from "./Replay";

export function Recorder({meta:initial}) {
  const [meta,setMeta]=useState(initial);
  useEffect(()=>{
    if(!document.referrer)return;
    const origin=new URL(document.referrer).origin;
    function receive(e){
      if(e.source!==parent || e.origin!==origin || e.data?.type!=="current-attempt" || e.data.meta?.event!==initial.event)return;
      setMeta(e.data.meta);
    }
    window.addEventListener("message",receive);
    return ()=>window.removeEventListener("message",receive);
  },[initial.event]);
  const feed = useReplay(meta.event);
  useEffect(() => {
    if (!document.referrer || window.parent === window) return;
    const parent = new URL(document.referrer);
    if (!["localhost", "127.0.0.1"].includes(parent.hostname)) return;
    const counts = {};
    for (const clip of feed.data?.clips ?? []) {
      counts[clip.attempt] = (counts[clip.attempt] ?? 0) + 1;
    }
    const root=document.querySelector("#root");
    const update=()=>window.parent.postMessage({
      type: "recording-summary", height:document.querySelector("#root").offsetHeight, counts, online: feed.online,
      recording: feed.data?.recording?.attempt
    }, parent.origin);
    update();
    const resize=new ResizeObserver(update);resize.observe(root);return ()=>resize.disconnect();
  }, [feed.online, feed.data]);
  return <div className="scoringDesk"><ReplayPanel meta={meta} feed={feed} archived={false} obs/></div>;
}
