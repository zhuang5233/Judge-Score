import {selectedFolder, chooseFolder, setFolder, clipName, copyNamed} from "./clip-files.mjs";
import {viewerLive} from "./viewer-live.mjs";
import {streamAddress} from "./local-live.mjs";
import {obsStatus,launchObs,obsClip} from "./obs.mjs";
import { createHash, randomUUID } from "node:crypto";
import { spawn, execFile } from "node:child_process";
import { promisify } from "node:util";
import { createReadStream, createWriteStream } from "node:fs";
import * as fs from "node:fs/promises";
import { pipeline } from "node:stream/promises";
import { Transform } from "node:stream";
import { networkInterfaces } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const run = promisify(execFile);
const root = fileURLToPath(new URL("../../赛事回放数据/", import.meta.url));
const loopback = new Set(["127.0.0.1", "::1", "::ffff:127.0.0.1"]);
const labels = ["event", "attempt", "title", "label"];
function identity(input) {
  for (const k of labels)
    if (
      typeof input?.[k] !== "string" ||
      !input[k].trim() ||
      input[k].length > 600
    )
      throw Error("缺少有效的赛事或跳次标识");
  const meta = Object.fromEntries(labels.map((k) => [k, input[k]]));
  if (typeof input.target === "string" && input.target.length <= 100)
    meta.target = input.target;
  if (typeof input.fileLabel === "string" && input.fileLabel.length <= 600) meta.fileLabel = input.fileLabel;
  return meta;
}
function reply(res, code, data) {
  res.writeHead(code, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(JSON.stringify(data));
}
async function body(req) {
  let str = "";
  for await (const chunk of req) {
    str += chunk;
    if (str.length > 8192) throw Error("请求太长");
  }
  return JSON.parse(str);
}
const stamp = () => Date.now();
const freshPlay = () => ({
  id: null,
  running: false,
  rate: 1,
  loop: false,
  position: 0,
  at: stamp(),
});
function projected(play, duration) {
  const t =
    play.position +
    (play.running ? ((stamp() - play.at) * play.rate) / 1000 : 0);
  return duration && play.running && play.loop
    ? t % duration
    : Math.min(t, duration || 0);
}
function localDevice(input) {
  if (process.platform === "darwin" && /^\d{1,3}$/.test(input))
    return ["-f", "avfoundation", "-framerate", "30", "-i", input + ":none"];
  if (process.platform === "win32" && input && input.length < 200)
    return ["-f", "dshow", "-i", "video=" + input];
  throw Error("请填写当前主机的视频采集设备编号或名称");
}
function cameraArgs(source) {
  if (source?.mode === "rtsp") {
    const u = new URL(source.input);
    if (u.protocol !== "rtsp:") throw Error("请输入摄像机的 RTSP 地址");
    return ["-rtsp_transport", "tcp", "-timeout", "5000000", "-i", u.href];
  }
  return localDevice(source?.input || "0");
}
export function replayService({
  directory = root,
  captureInput = cameraArgs,
  pickFolder = chooseFolder,
} = {}) {
  const events = new Map();
  let recording = null;
  async function load(event) {
    if (!event || event.length > 600) throw Error("缺少赛事编号");
    if (!events.has(event))
      events.set(
        event,
        (async () => {
          const folder = path.join(
            directory,
            createHash("sha256").update(event).digest("hex"),
          );
          const clips = [];
          for (const file of await fs.readdir(folder).catch((e) => {
            if (e.code === "ENOENT") return [];
            throw e;
          })) {
            if (!file.endsWith(".json")) continue;
            const clip = JSON.parse(
              await fs.readFile(path.join(folder, file), "utf8"),
            );
            if (clip.event === event && file === clip.id + ".json")
              clips.push(clip);
          }
          return {
            event,
            folder,
            clips,
            play: freshPlay(),
            listeners: new Set(),
            notice: "",
          };
        })().catch((e) => {
          events.delete(event);
          throw e;
        }),
      );
    return events.get(event);
  }
  function snapshot(s) {
    const p = s.play,
      duration = s.clips.find((c) => c.id === p.id)?.duration || 0,
      position = projected(p, duration);
    if (p.running && !p.loop && position >= duration)
      Object.assign(p, { running: false, position, at: stamp() });
    return {
      now: stamp(),
      play: { ...p, position, at: stamp() },
      clips: [...s.clips].sort((a, b) => b.created - a.created),
      notice: s.notice,
      recording:
        recording?.s === s
          ? {
              id: recording.id,
              label: recording.meta.label,
              target: recording.meta.target,
              attempt: recording.meta.attempt,
              since: recording.since,
              status: recording.status,
            }
          : null,
      cameraBusy: !!recording && recording.s !== s,
    };
  }
  function emit(s) {
    for (const fn of s.listeners) fn();
  }
  async function finish(s, id, meta, file, created, {destination, autoplay=false}={}) {
    destination ??= await selectedFolder(s.folder);
    const { stdout } = await run("ffprobe", [
      "-v",
      "error",
      "-select_streams",
      "v:0",
      "-show_entries",
      "stream=codec_type:format=duration",
      "-of",
      "json",
      file,
    ]);
    const probe = JSON.parse(stdout),
      duration = Number(probe.format?.duration);
    if (!probe.streams?.length || !(duration > 0))
      throw Error("录像没有可播放的视频轨道");
    const filename = await copyNamed(file, s.folder, clipName(meta, created));
    const clip = { ...meta, id, duration, created, filename };
    const manifest = path.join(s.folder, id + ".json");
    await fs.writeFile(manifest + ".part", JSON.stringify(clip), {
      flag: "wx",
    });
    await fs.rename(manifest + ".part", manifest);
    s.clips.push(clip);
    await fs.unlink(file).catch(()=>{});
    s.notice = "已保存 · " + filename;
    if (destination !== s.folder) {
      try {
        const exported = await copyNamed(path.join(s.folder, filename), destination, filename);
        s.notice = "已保存 · " + exported;
      } catch {
        s.notice = "本跳可回放。所选文件夹写入失败，录像已保存在主机赛事目录：" + filename;
      }
    }
    if (autoplay) s.play = { ...freshPlay(), id, running: true, rate: 0.5 };
    emit(s);
    return clip;
  }
  async function start(s, meta, source, program = false) {
    if (recording) throw Error("采集设备正在录制或保存");
    const livePath = new URL(streamAddress(s.folder)).pathname.replace(/\/$/, "");
    const args = program
      ? ["-rtsp_transport","tcp","-timeout","5000000","-analyzeduration","200000","-probesize","65536","-i","rtsp://127.0.0.1:18554" + livePath]
      : captureInput(source);
    const id = randomUUID(),
      file = path.join(s.folder, id + ".capture.mp4");
    const rec = {
      id,
      s,
      meta,
      since: stamp(),
      status: "正在连接",
      child: null,
    };
    recording = rec;
    try {
      await fs.mkdir(s.folder, { recursive: true });
      rec.destination = await selectedFolder(s.folder);
      const child = spawn(
        "ffmpeg",
        [
          "-hide_banner",
          "-loglevel",
          "error",
          "-progress",
          "pipe:1",
          ...args,
          "-map",
          "0:v:0",
          "-an",
          ...(program ? ["-c:v","copy"] : ["-vf",
          "pad=ceil(iw/2)*2:ceil(ih/2)*2",
          "-c:v",
          "libx264",
          "-preset",
          "ultrafast",
          "-pix_fmt",
          "yuv420p"]),
          "-movflags",
          "+frag_keyframe+empty_moov+default_base_moof",
          "-f",
          "mp4",
          "-n",
          file,
        ],
        { stdio: ["pipe", "pipe", "pipe"] },
      );
      rec.child = child;
      child.stdin.on("error", () => {});
      child.stderr.resume();
      child.on("error", () => {});
      const timeout = setTimeout(() => {
        if (rec.status === "正在连接") child.kill("SIGINT");
      }, 15000);
      child.stdout.on("data", (b) => {
        if (rec.status === "正在连接" && /frame=\s*[1-9]/.test(String(b))) {
          rec.status = "录制中";
          emit(s);
        }
      });
      child.once("close", async () => {
        clearTimeout(timeout);
        try {
          const saved = await finish(s, id, meta, file, rec.since, {
            destination: rec.destination, autoplay: rec.status === "正在保存",
          });
          if(program && rec.status !== "正在保存")
            s.notice = "节目流中断，已保留收到的 " + saved.duration.toFixed(1) + " 秒 · " + meta.label;
        } catch {
          s.notice = "本段未生成可用录像。请检查设备权限、视频源和 FFmpeg。";
        } finally {
          if (recording === rec) recording = null;
          emit(s);
        }
      });
      s.notice = "";
      emit(s);
    } catch (e) {
      recording = null;
      throw e;
    }
  }
  function stop(rec) {
    if (!rec?.child || rec.status === "正在保存") return;
    rec.status = "正在保存";
    rec.child.stdin.write("q\n");
    emit(rec.s);
    setTimeout(() => {
      if (recording === rec) rec.child.kill("SIGINT");
    }, 3000).unref();
    setTimeout(() => {
      if (recording === rec) rec.child.kill("SIGKILL");
    }, 8000).unref();
  }
  function command(s, x) {
    if(x.op==="live"){
      s.play={...freshPlay(),live:true};
      emit(s);
      return;
    }
    const p = s.play,
      clip = s.clips.find(
        (c) => c.id === (["select", "replay"].includes(x.op) ? x.id : p.id),
      );
    if (!clip) throw Error("请先选择本场录像");
    const pos = projected(p, clip.duration);
    if (["select", "replay"].includes(x.op))
      s.play = { ...freshPlay(), id: clip.id, running: x.op === "replay" };
    else {
      if (x.id !== p.id) throw Error("当前回放已切换，请重新操作");
      Object.assign(p, { position: pos, at: stamp() });
      if (x.op === "play") {
        if (pos >= clip.duration) p.position = 0;
        p.running = true;
      } else if (x.op === "restart") { p.position=0; p.running=true; } else if (x.op === "pause") p.running = false;
      else if (x.op === "seek" && Number.isFinite(x.value))
        p.position = Math.max(0, Math.min(clip.duration, x.value));
      else if (x.op === "rate" && [0.25, 0.5, 1, 2].includes(x.value))
        p.rate = x.value;
      else if (x.op === "loop") p.loop = !!x.value;
      else throw Error("无效播放指令");
    }
    emit(s);
  }
  async function media(req, res, s, id) {
    const clip = s.clips.find((c) => c.id === id);
    if (!clip)
      return reply(res, 404, { error: "录像不存在" });
    const name = clip.filename || id + ".mp4";
    if (path.basename(name) !== name || !name.endsWith(".mp4")) throw Error("录像文件名无效");
    const file = path.join(s.folder, name),
      { size } = await fs.stat(file);
    let a = 0,
      b = size - 1;
    const range = req.headers.range;
    if (range) {
      const m = /^bytes=(\d*)-(\d*)$/.exec(range);
      if (!m || (!m[1] && !m[2])) {
        res.writeHead(416);
        return res.end();
      }
      if (m[1]) {
        a = Number(m[1]);
        if (m[2]) b = Math.min(b, Number(m[2]));
      } else a = Math.max(0, size - Number(m[2]));
      if (a > b || a >= size) {
        res.writeHead(416, { "Content-Range": "bytes */" + size });
        return res.end();
      }
    }
    res.writeHead(range ? 206 : 200, {
      "Content-Type": "video/mp4",
      "Accept-Ranges": "bytes",
      "Content-Length": b - a + 1,
      ...(range ? { "Content-Range": `bytes ${a}-${b}/${size}` } : {}),
    });
    if (req.method === "HEAD") return res.end();
    const stream = createReadStream(file, { start: a, end: b });
    res.on("close", () => stream.destroy());
    stream.on("error", () => res.destroy());
    stream.pipe(res);
  }
  async function middleware(req, res, next) {
    const url = new URL(req.url, "http://localhost"),
      prefix = "/scoring-replay/";
    if (!url.pathname.startsWith(prefix)) return next();
    const route = url.pathname.slice(prefix.length);
    try {
      const host = new URL("http://" + req.headers.host);
      const master =
        loopback.has(req.socket.remoteAddress) &&
        ["localhost", "127.0.0.1", "[::1]"].includes(host.hostname);
      const whep = /^whep(?:\/([a-zA-Z0-9-]+))?$/.exec(route);
      if (whep) {
        const origin = req.headers.origin;
        const expected = (master ? "http://" : "https://") + req.headers.host;
        if (!loopback.has(req.socket.remoteAddress) || (origin && origin !== expected))
          return reply(res,403,{error:"实时观看来源无效"});
        const s = await load(url.searchParams.get("event"));
        return await viewerLive(req,res,whep[1],s.folder,s.event);
      }
      if (
        req.method === "POST" &&
        (!master || req.headers.origin !== host.origin)
      )
        return reply(res, 403, { error: "请在计分主机的 localhost 页面操作" });
      const s = await load(url.searchParams.get("event"));
      if(route==="obs-status" && req.method==="GET" && master) {
        return reply(res,200,{...await obsStatus(s.folder),saveDirectory:await selectedFolder(s.folder)});
      }
      if (route === "state" && req.method === "GET") {
        const addrs = Object.values(networkInterfaces())
          .flat()
          .filter((i) => i?.family === "IPv4" && !i.internal)
          .map((i) => i.address);
        return reply(res, 200, {
          ...snapshot(s),
          master,
          addresses: master ? addrs : [],
        });
      }
      if (route === "events" && req.method === "GET") {
        res.writeHead(200, {
          "Content-Type": "text/event-stream",
          "Cache-Control": "no-store",
          Connection: "keep-alive",
        });
        const send = () =>
          res.write("data: " + JSON.stringify(snapshot(s)) + "\n\n");
        s.listeners.add(send);
        send();
        const timer = setInterval(send, 1000);
        res.on("close", () => {
          clearInterval(timer);
          s.listeners.delete(send);
        });
        return;
      }
      if (route.startsWith("clip/") && ["GET", "HEAD"].includes(req.method))
        return await media(req, res, s, route.slice(5));
      if (route === "import" && req.method === "POST") {
        const meta = identity(
          JSON.parse(decodeURIComponent(req.headers["x-jump-info"] || "{}")),
        );
        if (meta.event !== s.event) throw Error("录像赛事不匹配");
        await fs.mkdir(s.folder, { recursive: true });
        const id = randomUUID(),
          tmp = path.join(s.folder, id + ".upload"),
          out = tmp + ".mp4";
        let bytes = 0;
        try {
          await pipeline(
            req,
            new Transform({
              transform(chunk, enc, cb) {
                bytes += chunk.length;
                cb(
                  bytes > 2 * 1024 ** 3 ? Error("单段录像超过 2 GB") : null,
                  chunk,
                );
              },
            }),
            createWriteStream(tmp, { flags: "wx" }),
          );
          await run("ffmpeg", [
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file",
            "-format_whitelist",
            "mov,matroska,webm",
            "-i",
            tmp,
            "-map",
            "0:v:0",
            "-an",
            "-vf",
            "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-n",
            out,
          ]);
          return reply(res, 200, await finish(s, id, meta, out, stamp()));
        } catch {
          throw Error("导入失败，请检查视频格式、磁盘空间与 FFmpeg。");
        } finally {
          await Promise.all([
            fs.rm(tmp, { force: true }),
            fs.rm(out, { force: true }),
          ]);
        }
      }
      if (
        route === "command" &&
        req.method === "POST" &&
        req.headers["content-type"] === "application/json"
      ) {
        const x = await body(req);
        if(x.op==="choose-directory" || x.op==="set-directory"){
          if(recording?.s===s)throw Error("请在本跳保存完成后更改文件夹");
          const selected = x.op==="choose-directory" ? await pickFolder() : x.path;
          if(x.op==="choose-directory" && selected == null)
            return reply(res,200,{cancelled:true});
          if(recording?.s===s)throw Error("请在本跳保存完成后更改文件夹");
          return reply(res,200,{saveDirectory:await setFolder(s.folder,selected)});
        }else if(x.op==="obs-open"){
          await launchObs(s.folder);
          if(!s.play.id) command(s,{op:"live"});
        }else if(x.op==="obs-start"){
          const meta=identity(x.meta);
          if(meta.event!==s.event)throw Error("本跳与赛事不匹配");
          if(!(await obsStatus(s.folder)).streaming)throw Error("请等待本场 OBS 现场推流就绪");
          await start(s,meta,null,true);
        }else if(["obs-save","obs-replay","obs-extract"].includes(x.op)){
          const meta=identity(x.meta);
          if(meta.event!==s.event)throw Error("本跳与赛事不匹配");
          const id=randomUUID(),file=path.join(s.folder,id+".part.mp4"),created=stamp();
          try{
            await obsClip(s.folder,x.op==="obs-replay"?{...x,op:"obs-save"}:x,file);
            await finish(s,id,meta,file,created,{autoplay:x.op!=="obs-extract"});
          }finally{await fs.rm(file,{force:true})}
        }else if (x.op === "start") {
          const meta = identity(x.meta);
          if (meta.event !== s.event) throw Error("赛事标识不匹配");
          await start(s, meta, x.source);
        } else if (x.op === "stop") {
          if (recording?.s !== s || recording.id !== x.id)
            throw Error("录制场次已变更");
          stop(recording);
        } else command(s, x);
        return reply(res, 200, snapshot(s));
      }
      reply(res, 404, { error: "无此操作" });
    } catch (e) {
      if (!res.headersSent && !res.destroyed)
        reply(res, 400, { error: e.message });
    }
  }
  function install(server) {
    server.middlewares.use(middleware);
    server.httpServer?.once("close", () => stop(recording));
  }
  return {
    name: "scoring-replay",
    configureServer: install,
    configurePreviewServer: install,
  };
}
