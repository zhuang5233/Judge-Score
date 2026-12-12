import React,{useEffect,useRef,useState} from "react";
import "./vendor/mediamtx-reader.js";

export function ObsMonitor({status,viewerUrl}){
  const video=useRef(null);
  const [state,setState]=useState("正在接收实时画面…");
  const url=viewerUrl || (status?.streaming ? new URL("whep",status.liveUrl).href : null);
  useEffect(()=>{
    if(!url)return;
    const el=video.current;
    let active=true;
    setState("正在接收实时画面…");
    const reader=new window.MediaMTXWebRTCReader({
      url,
      onTrack(evt){
        if(!active || evt.track.kind!=="video")return;
        // A silent judging monitor has no need to wait for audio synchronization.
        if("jitterBufferTarget" in evt.receiver)evt.receiver.jitterBufferTarget=0;
        if("playoutDelayHint" in evt.receiver)evt.receiver.playoutDelayHint=0;
        el.srcObject=new MediaStream([evt.track]);
      },
      onError(){if(active)setState("直播连接中断，正在重连…")}
    });
    return ()=>{active=false;reader.close();el.srcObject=null};
  },[url]);
  const waiting=!status?.connected?"等待启动本场 OBS":status.managed?"等待本场推流；如已手动停止，请在 OBS 点「开始推流」":"当前使用旧配置。结束录制并退出 OBS 后，点「启动本场 OBS」。";
  const message=url?state:status?.relayError||waiting;
  return <div className="replayScreen obsMonitor">
    {url && <video ref={video} aria-label="本场 OBS 实时机位" autoPlay playsInline muted onPlaying={()=>setState("")}/>}
    {message && <span className="monitorWaiting" role="status">{message}</span>}
  </div>;
}
