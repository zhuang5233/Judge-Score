import {createHash} from "node:crypto";
import {spawn} from "node:child_process";
import {fileURLToPath} from "node:url";
import path from "node:path";

const directory=fileURLToPath(new URL("./mediamtx/",import.meta.url));
const base="http://127.0.0.1:18489/";
let processHandle,starting;
export function streamAddress(folder){
  const key=createHash("sha256").update(path.resolve(folder)).digest("hex").slice(0,32);
  return base+"ae-"+key+"/";
}

async function start(){
  const child=spawn(path.join(directory,"mediamtx"),[path.join(directory,"score.yml")],{cwd:directory,stdio:["ignore","pipe","pipe"]});
  processHandle=child;
  let failure,ready=false;
  const inspect=data=>{
    const line=data.toString();
    if(line.includes("[WebRTC] started with listeners") && line.includes("18489"))ready=true;
    if(line.includes("ERR"))failure=line.trim().slice(-240);
    process.stderr.write(line);
  };
  child.stdout.on("data",inspect);child.stderr.on("data",inspect);
  child.on("error",err=>failure=err.message);
  child.once("exit",()=>{failure ||= "本机直播服务已退出";if(processHandle===child)processHandle=null});
  for(let i=0;i<60 && !ready && !failure;i++)await new Promise(r=>setTimeout(r,100));
  if(failure || !ready){child.kill();throw Error("本机低延迟服务未启动："+(failure||"启动超时"))}
}
export async function ensureLiveRelay(){
  if(starting)return starting;
  if(processHandle && processHandle.exitCode===null && !processHandle.killed)return;
  starting=start().finally(()=>{starting=null});
  return starting;
}
export function closeLiveRelay(){processHandle?.kill("SIGTERM")}
