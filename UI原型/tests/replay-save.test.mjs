import test from "node:test";
import assert from "node:assert/strict";
import {createServer} from "node:http";
import {mkdtemp, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {setTimeout as wait} from "node:timers/promises";
import {replayService} from "../replay/service.mjs";

async function session(t, input) {
  const directory=await mkdtemp(join(tmpdir(),"replay-save-"));
  const server=createServer();
  replayService({directory,captureInput:()=>input}).configureServer({
    httpServer:server,middlewares:{use:fn=>server.on("request",fn)}
  });
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  t.after(async()=>{
    await new Promise(resolve=>server.close(resolve));
    await rm(directory,{recursive:true,force:true});
  });
  const origin="http://127.0.0.1:"+server.address().port;
  async function request(op,fields){
    const route=op?"command":"state";
    const res=await fetch(origin+"/scoring-replay/"+route+"?event=demo",op && {
      method:"POST",headers:{origin,"Content-Type":"application/json"},body:JSON.stringify({op,...fields})
    });
    const state=await res.json();
    assert.equal(res.status,200,state.error);
    return state;
  }
  async function until(check){
    for(let n=0;n<100;n++){
      const state=await request();
      if(check(state))return state;
      await wait(50);
    }
    assert.fail("录像状态未按预期更新");
  }
  return {request,until};
}
const meta={event:"demo",attempt:"1",title:"试录",label:"第一跳"};

test("saving a recorded clip broadcasts half-speed playback and allows manual speed changes",async t=>{
  const {request,until}=await session(t,["-re","-f","lavfi","-i","testsrc2=size=160x90:rate=25"]);
  await request("live");
  const {recording:{id}}=await request("start",{meta});
  await until(s=>s.recording?.status==="录制中");
  await wait(800);
  await request("stop",{id});
  const saved=await until(s=>!s.recording);
  assert.equal(saved.clips[0].id,id);
  assert.equal(saved.play.id,id);
  assert.equal(saved.play.running,true);
  assert.equal(saved.play.rate,0.5);
  assert.equal(saved.play.loop,false);
  assert.ok(saved.play.position<0.25);
  assert.equal((await request("rate",{id,value:1})).play.rate,1);
  assert.equal((await request("live")).play.live,true);
});

test("an unusable recording leaves the live view in place",async t=>{
  const {request,until}=await session(t,["-f","lavfi","-i","invalid_test_source"]);
  await request("live");
  await request("start",{meta});
  const state=await until(s=>!s.recording);
  assert.equal(state.clips.length,0);
  assert.equal(state.play.live,true);
  assert.equal(state.play.running,false);
});
