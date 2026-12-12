import {ensureLiveRelay,streamAddress} from "./local-live.mjs";
import * as fs from "node:fs/promises";
import path from "node:path";
import os from "node:os";
import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {randomUUID,createHash} from "node:crypto";
const run=promisify(execFile);
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const busy=new Set();

export async function obsStatus(folder){
  const dir=path.join(folder,"obs");
  const [stamp,rec,buf,stream,profile]=(await fs.readFile(path.join(dir,"heartbeat"),"utf8").catch(()=>"")).trim().split(" ");
  const connected=Math.abs(Date.now()/1000-Number(stamp))<4;
  const files=(await fs.readdir(dir,{withFileTypes:true}).catch(()=>[])).filter(f=>f.isFile() && f.name.endsWith(".mkv") && !f.name.startsWith("Replay")).map(f=>f.name).sort().reverse();
  const starts={};
  for(const f of files){
    const match=/^(\d{4})-(\d{2})-(\d{2}) (\d{2})-(\d{2})-(\d{2})\.mkv$/.exec(f);
    if(match){
      const [year,month,day,hour,minute,second]=match.slice(1).map(Number);
      starts[f]=new Date(year,month-1,day,hour,minute,second).getTime()/1000;
    }
  }
  const url=streamAddress(folder);
  const expected="AE-Live-"+createHash("sha256").update(path.resolve(folder,"obs")).digest("hex").slice(0,16);
  const managed=connected && profile===expected;
  let relayError="";
  if(managed){try{await ensureLiveRelay()}catch(err){relayError=err.message}}
  const disk=await fs.statfs(folder).catch(()=>fs.statfs(path.dirname(folder))).catch(()=>null);
  return {replayVersion:4,storage:folder,freeBytes:disk ? disk.bavail*disk.bsize : null,connected,starts,managed,relayError,streaming:managed && !relayError && stream==="true",liveUrl:managed ? url : null,recording:connected && rec==="true",buffer:connected && buf==="true",files};
}

export function lowLatencyProfile(ini){
  let found=false;
  const tuned=ini.replace(/^\[SimpleOutput\](?:\r?\n|$)([\s\S]*?)(?=^\[|(?![\s\S]))/m,(block,body)=>{
    found=true;
    const newline=block.includes("\r\n")?"\r\n":"\n";
    for(const [key,value] of [["UseAdvanced","true"],["x264Settings","bframes=0 rc-lookahead=0 sync-lookahead=0 mbtree=0 sliced-threads=1 threads=4 keyint=15"]]){
      const pattern=new RegExp("^"+key+"=[^\\r\\n]*","m");
      body=pattern.test(body)?body.replace(pattern,key+"="+value):key+"="+value+newline+body;
    }
    return "[SimpleOutput]"+newline+body;
  });
  if(!found)throw Error("本场 OBS 配置缺少 SimpleOutput，请核对配置文件");
  return tuned.replace(/^RecRBTime=60\s*$/m,"RecRBTime=120").replace(/^RecRBSize=256\s*$/m,"RecRBSize=512");
}

export async function launchObs(folder){
  const status=await obsStatus(folder);
  await ensureLiveRelay();
  if(status.connected){
    if(!status.managed)throw Error("当前 OBS 使用旧配置。请结束本场录制并退出 OBS，再从控制台启动直播。");
    return;
  }
  await fs.access("/Applications/OBS.app").catch(()=>{throw Error("请先将 OBS Studio 安装到「应用程序」")});
  const running=await run("pgrep",["-x","OBS"]).then(()=>true,()=>false);
  if(running)throw Error("OBS 已打开。请先保存并退出已有 OBS 会话，再启动本场专用配置");
  const dir=path.resolve(folder,"obs");
  await fs.mkdir(dir,{recursive:true,mode:0o700});
  const key="AE-"+createHash("sha256").update(dir).digest("hex").slice(0,16);
  const basic=path.join(os.homedir(),"Library/Application Support/obs-studio/basic");
  const profileName=key.replace("AE-","AE-Live-");
  const profile=path.join(basic,"profiles",profileName);
  const scriptDir=path.join(basic,"profiles",key);
  await fs.mkdir(scriptDir,{recursive:true});
  await fs.mkdir(profile,{recursive:true});
  await fs.mkdir(path.join(basic,"scenes"),{recursive:true});
  async function initial(file,value){
    try{await fs.writeFile(file,value,{flag:"wx",mode:0o600})}catch(e){if(e.code!=="EEXIST")throw e}
  }
  await initial(path.join(profile,"basic.ini"),`[General]
Name=${profileName}
[Output]
Mode=Simple
[SimpleOutput]
FilePath=${dir}
RecFormat2=mkv
RecQuality=Stream
RecRB=true
RecRBTime=120
RecRBSize=512
RecRBPrefix=Replay
VBitrate=6000
StreamEncoder=x264
StreamAudioEncoder=opus
UseAdvanced=true
Preset=veryfast
x264Settings=bframes=0 rc-lookahead=0 sync-lookahead=0 mbtree=0 sliced-threads=1 threads=4 keyint=15
RecEncoder=x264
[Video]
BaseCX=1280
BaseCY=720
OutputCX=1280
OutputCY=720
FPSCommon=30
[Hotkeys]
ReplayBuffer={"ReplayBuffer.Save":[{"key":"OBS_KEY_F12","control":true,"shift":true}]}
`);
  const iniPath=path.join(profile,"basic.ini");
  const ini=await fs.readFile(iniPath,"utf8");
  const tuned=lowLatencyProfile(ini);
  if(tuned!==ini)await fs.writeFile(iniPath,tuned);
  // The host owns this separate profile. Existing jury and user streaming profiles keep their destinations.
  const service=JSON.stringify({type:"whip_custom",settings:{server:streamAddress(folder)+"whip",bearer_token:""}});
  const serviceFile=path.join(profile,"service.json");
  await fs.writeFile(serviceFile+".tmp",service,{mode:0o600});
  await fs.rename(serviceFile+".tmp",serviceFile);
  const script=path.join(scriptDir,"aerial-replay.lua");
  await fs.writeFile(script,"local dir = "+JSON.stringify(dir)+"\n"+await fs.readFile(new URL("./obs-bridge.lua",import.meta.url),"utf8"));
  const deviceInfo=await run("system_profiler",["SPCameraDataType","-json"]);
  const cameras=JSON.parse(deviceInfo.stdout).SPCameraDataType??[];
  const camera=cameras.find(c=>/MacBook|FaceTime/i.test(c._name))||cameras[0];
  const id=randomUUID(),scene="比赛机位",name="主摄像机";
  const sources=camera?[{name,uuid:id,id:"macos-avcapture",versioned_id:"macos-avcapture",enabled:true,muted:true,settings:{device:camera["spcamera_unique-id"],device_name:camera._name}}]:[];
  sources.push({name:scene,uuid:randomUUID(),id:"scene",settings:{items:camera?[{name,source_uuid:id,id:1,visible:true,align:5,pos:{x:0,y:0},scale:{x:1,y:1},bounds_type:2,bounds:{x:1280,y:720}}]:[]}});
  await initial(path.join(basic,"scenes",key+".json"),JSON.stringify({name:key,current_scene:scene,current_program_scene:scene,scene_order:[{name:scene}],sources,modules:{"scripts-tool":[{path:script,settings:{}}]}}));
  await run("open",["-a","/Applications/OBS.app","--args","--profile",profileName,"--collection",key,"--startstreaming","--startrecording","--startreplaybuffer"]);
}

export async function obsClip(folder,request,output){
  const dir=path.resolve(folder,"obs");
  let source;
  const args=[];
  if(request.op==="obs-save"){
    if(busy.has(dir)) throw Error("上一段缓存正在保存");
    busy.add(dir);
    try{
      const state=await obsStatus(folder);
      if(!state.buffer)throw Error("OBS 缓存未启动，请检查主机状态");
      const token=randomUUID(),ack=path.join(dir,"saved-"+token);
      const tmp=path.join(dir,token+".tmp");
      await fs.writeFile(tmp,token);
      await fs.rename(tmp,path.join(dir,"request"));
      for(let i=0;i<80 && !source;i++){
        await sleep(250);
        source=await fs.readFile(ack,"utf8").catch(()=>"");
      }
      if(!source)throw Error("未收到 OBS 保存回执，请从本场原片补取");
      await fs.unlink(ack);
    }finally{busy.delete(dir)}
  }else{
    const start=Number(request.start),length=Number(request.length);
    if(typeof request.file!=="string" || !(await obsStatus(folder)).files.includes(request.file))throw Error("请选择本场 OBS 原片");
    if(!Number.isFinite(start)||start<0||!Number.isFinite(length)||length<=0||length>600)throw Error("请输入有效起点和片长（最多 600 秒）");
    source=path.join(dir,request.file);
    args.push("-ss",String(start));
  }
  if(path.dirname(await fs.realpath(source))!==await fs.realpath(dir))throw Error("OBS 输出不在本场原片目录，请检查专用配置");
  const trim=request.op==="obs-extract"?["-t",String(request.length)]:[];
  // A complete H.264 replay buffer can be remuxed without decoding or another lossy encode.
  // Precise excerpts still require decoding at their requested start and end.
  if(request.op==="obs-save"){
    const probe=await run("ffprobe",["-v","error","-select_streams","v:0","-show_entries","stream=codec_name,pix_fmt","-of","json",source]);
    const video=JSON.parse(probe.stdout).streams?.[0];
    if(video?.codec_name==="h264" && ["yuv420p","yuvj420p"].includes(video.pix_fmt)){
      try{
        await run("ffmpeg",["-v","error","-nostdin","-i",source,"-map","0:v:0","-an","-c:v","copy","-movflags","+faststart","-n",output],{timeout:120000});
        return;
      }catch{await fs.rm(output,{force:true})}
    }
  }
  await run("ffmpeg",["-v","error","-nostdin",...args,"-i",source,...trim,"-map","0:v:0","-an","-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-movflags","+faststart","-n",output],{timeout:180000});
  if(trim.length){
    const {stdout}=await run("ffprobe",["-v","error","-show_entries","format=duration","-of","csv=p=0",output]);
    if(!(Number(stdout.trim())>=Number(request.length)-0.08 && Number(stdout.trim())>0))throw Error("原片未覆盖完整时间段，请核对起点与片长");
  }
}
