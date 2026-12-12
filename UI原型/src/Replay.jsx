import {ObsMonitor} from "./ObsMonitor";
import {ObsCapture} from "./ObsCapture";
import React, { useEffect, useRef, useState } from "react";
import {
  VideoCamera,
  Play,
  Pause,
  UploadSimple,
  Circle,
  Stop,
  ArrowsOut,
  LinkSimple,
} from "@phosphor-icons/react";
import { B, Card, Tag } from "./common";

const endpoint = (route, event) =>
  "/scoring-replay/" + route + "?" + new URLSearchParams({ event });
const clock = (t = 0) =>
  [Math.floor(Math.max(t, 0) / 60), Math.floor(Math.max(t, 0) % 60)]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
export function useReplay(event) {
  const [data, set] = useState(null),
    [online, connect] = useState(false),
    [host, setHost] = useState({ master: false, addresses: [] });
  useEffect(() => {
    let cancelled = false,
      feed,
      timer;
    set(null);
    connect(false);
    setHost({ master: false, addresses: [] });
    if (
      !event ||
      !/^https?:$/.test(location.protocol) ||
      typeof EventSource === "undefined"
    )
      return;
    async function open() {
      try {
        const res = await fetch(endpoint("state", event));
        if (!res.ok) throw Error();
        const info = await res.json();
        if (!info.play) throw Error();
        if (cancelled) return;
        setHost({ master: info.master, addresses: info.addresses });
        set(info);
        connect(true);
        feed = new EventSource(endpoint("events", event));
        feed.onmessage = ({ data }) => {
          if (!cancelled) {
            set(JSON.parse(data));
            connect(true);
          }
        };
        feed.onerror = () => {
          if (!cancelled) connect(false);
        };
      } catch {
        if (!cancelled) {
          connect(false);
          timer = setTimeout(open, 2500);
        }
      }
    }
    open();
    return () => {
      cancelled = true;
      clearTimeout(timer);
      feed?.close();
    };
  }, [event]);
  return { data, online, ...host };
}
function replayTarget(record) {
  if (record.target) return record.target;
  // Older saved clips carry the bib and team member in the display label.
  const fields = record.label.split(" · ");
  const athlete = fields.find((part) => /^\S+号 /.test(part));
  const member = fields.find((part) => /^成员 \d+$/.test(part));
  return athlete
    ? [athlete.split("号 ")[0] + " 号", member].filter(Boolean).join(" · ")
    : record.label;
}
function Screen({ event, data, online, viewer = false }) {
  const video = useRef(null),
    box = useRef(null),
    latest = useRef(null);
  const [blocked, block] = useState(false),
    [mediaError, fail] = useState(false);
  const clip = data?.clips.find((c) => c.id === data.play.id);
  useEffect(() => {
    fail(false);
    block(false);
  }, [clip?.id]);
  function sync() {
    const el = video.current,
      packet = latest.current;
    if (!el || el.readyState < 1 || !packet) return;
    const { p, time, duration, online } = packet;
    if (!online) {
      el.pause();
      return;
    }
    const t =
      p.position +
      (p.running ? ((performance.now() - time) * p.rate) / 1000 : 0);
    const target = p.loop ? t % duration : Math.min(t, duration);
    if (Math.abs(el.currentTime - target) > (p.running ? 0.2 : 0.05))
      el.currentTime = target;
    el.playbackRate = p.rate;
    el.loop = p.loop;
    if (p.running && el.paused && !el.ended)
      el.play()
        .then(() => block(false))
        .catch(() => block(true));
    if (!p.running && !el.paused) el.pause();
  }
  useEffect(() => {
    latest.current = clip
      ? {
          p: data.play,
          time: performance.now(),
          duration: clip.duration,
          online,
        }
      : null;
    sync();
  }, [data, online, clip]);
  return (
    <div className="replayScreen" ref={box}>
      {clip ? (
        <video
          key={clip.id}
          ref={video}
          src={endpoint("clip/" + clip.id, event)}
          muted
          playsInline
          preload="auto"
          onCanPlay={sync}
          onLoadedMetadata={sync}
          onError={() => fail(true)}
        />
      ) : (
        <div className="screenIdle">
          <VideoCamera size={32} />
          <strong>{viewer ? "等待主机选择录像" : "等待选择录像"}</strong>
        </div>
      )}
      {clip && !viewer && (
        <small className="pictureLabel" title={clip.label}>
          回放 {replayTarget(clip)}
        </small>
      )}
      {mediaError && (
        <span className="pictureMessage">
          无法读取此段录像，请检查主机录像文件。
        </span>
      )}
      {blocked && (
        <button
          className="pictureMessage"
          onClick={() => {
            video.current
              ?.play()
              .then(() => {
                block(false);
                sync();
              })
              .catch(() => {});
          }}
        >
          点击跟随播放
        </button>
      )}
      {!viewer && <button
        className="screenExpand"
        aria-label="全屏回放"
        onClick={() => {
          if (document.fullscreenElement) document.exitFullscreen();
          else box.current?.requestFullscreen?.().catch(() => {});
        }}
      >
        <ArrowsOut size={16} />
      </button>}
    </div>
  );
}
export function ReplayLink({ event }) {
  const url = new URL(
    location.protocol === "file:" ? "http://127.0.0.1:4273/" : location.href,
  );
  url.search = "";
  url.hash = "";
  url.searchParams.set("replayView", event);
  return (
    <a className="btn" href={url.href} target="_blank" rel="noreferrer">
      <VideoCamera />
      观看同步回放
    </a>
  );
}
export function ReplayViewer({ event }) {
  const { data, online } = useReplay(event);
  return (
    <main className="replayViewer">
      {data?.play.live && online
        ? <ObsMonitor viewerUrl={new URL(endpoint("whep",event),location.href).href}/>
        : <Screen event={event} data={data} online={online} viewer />}
    </main>
  );
}
export async function replayCommand(event, op, extra = {}) {
  const res = await fetch(endpoint("command", event), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ op, ...extra }),
  });
  if (!res.ok) throw Error((await res.json()).error || "回放操作失败");
}
export function ReplayPanel({ meta, archived, feed, obs=false }) {
  const { event, attempt } = meta,
    { data, online, master, addresses } = feed;
  const [mode,setMode]=useState(meta.history==="1"?"replay":"live");
  const [obsStatus,setObsStatus]=useState(null);
  const liveMode=obs && mode==="live";
  useEffect(()=>{
    if(!obs)return;
    if(data?.play.id)setMode("replay");
    else if(data?.play.live && meta.history!=="1")setMode("live");
  },[obs,data?.play.id,data?.play.live,meta.history]);
  const [scope, scopeTo] = useState("本跳"),
    [busy, work] = useState(false),
    [msg, say] = useState(""),
    [source, sourceTo] = useState("device"),
    [device, setDevice] = useState(""),
    [rtsp, setRtsp] = useState(""),
    [scrub, seekTo] = useState(null),
    [playerOpen, setPlayerOpen] = useState(
      () => obs || !window.matchMedia?.("(max-width: 1029px)").matches,
    );
  useEffect(() => {
    const query = window.matchMedia?.("(max-width: 1029px)");
    if (!query || obs) return;
    const resize = () => setPlayerOpen(!query.matches);
    query.addEventListener("change", resize);
    return () => query.removeEventListener("change", resize);
  }, []);
  const pick = useRef(null),
    lock = useRef(false),
    active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  const rec = data?.recording,
    play = data?.play,
    clip = data?.clips.find((c) => c.id === play.id);
  const clips = (data?.clips || []).filter(
    (c) => scope === "本场" || c.attempt === attempt,
  );
  const disabled = !online || !master || busy,
    noTransport = disabled || !clip;
  const watch = new URL(location.href);
  watch.search = "";
  watch.hash = "";
  watch.searchParams.set("replayView", event);
  if (!obs && addresses[0]) watch.hostname = addresses[0];
  async function action(fn) {
    if (lock.current) return;
    lock.current = true;
    work(true);
    say("");
    try {
      await fn();
    } catch (e) {
      if (active.current) say(e.message);
    } finally {
      lock.current = false;
      if (active.current) work(false);
    }
  }
  async function post(op, extra = {}) {
    await replayCommand(event, op, { id: clip?.id, ...extra });
  }
  function send(op, extra) {
    return action(async () => {
      await post(op, extra);
      if (op === "obs-replay" || op === "replay" || op === "restart") setMode("replay");
      if (op === "live") setMode("live");
    });
  }
  async function upload(file) {
    if (!file) return;
    await action(async () => {
      const res = await fetch(endpoint("import", event), {
        method: "POST",
        headers: {
          "Content-Type": "application/octet-stream",
          "X-Jump-Info": encodeURIComponent(JSON.stringify(meta)),
        },
        body: file,
      });
      if (!res.ok) throw Error((await res.json()).error || "录像导入失败");
      const saved = await res.json();
      if (active.current) say("已关联本跳 · " + saved.label);
    });
  }
  return (
    <Card
      title="视频回放"
      className="deskReplay"
      extra={
        <div className="replayHeading">
          <Tag tone={rec ? "amber" : "stone"}>
            {rec ? rec.status : online ? "主机在线" : "服务未连接"}
          </Tag>
          <button
            className="textbtn mobilePlayerToggle"
            aria-expanded={playerOpen}
            aria-controls="deskReplayPlayer"
            onClick={() => setPlayerOpen(!playerOpen)}
          >
            {playerOpen ? "收起画面" : "展开画面"}
          </button>
        </div>
      }
    >
      <div id="deskReplayPlayer" hidden={!playerOpen}>
        {obs && <div className="monitorTabs" aria-label="监视器画面">
          <button type="button" aria-pressed={liveMode} disabled={disabled} onClick={()=>send("live")}>{liveMode ? "现场机位" : "返回实时（全席）"}</button>
          <button type="button" aria-pressed={!liveMode} onClick={()=>setMode("replay")}>录像回放</button>
        </div>}
        {liveMode?<ObsMonitor status={obsStatus}/>:<><Screen event={event} data={data} online={online} />
        <div className="replayTimeline">
          <span>{clock(scrub ?? play?.position)}</span>
          <input
            aria-label="回放进度"
            type="range"
            min="0"
            step=".05"
            max={clip?.duration || 1}
            value={scrub ?? play?.position ?? 0}
            disabled={noTransport}
            onChange={(e) => seekTo(+e.target.value)}
            onPointerUp={(e) => {
              send("seek", { value: +e.currentTarget.value });
              seekTo(null);
            }}
            onKeyDown={(e) => {
              const t = Number(e.currentTarget.value),
                end = clip?.duration || 0;
              const keys = {
                Home: 0,
                End: end,
                ArrowLeft: t - 0.1,
                ArrowRight: t + 0.1,
                ArrowDown: t - 1,
                ArrowUp: t + 1,
              };
              if (Object.hasOwn(keys, e.key)) {
                e.preventDefault();
                send("seek", {
                  value: Math.max(0, Math.min(end, keys[e.key])),
                });
                seekTo(null);
              }
            }}
            onBlur={() => seekTo(null)}
          />
          <span>{clock(clip?.duration)}</span>
        </div>
        <div className="transport">
          <B
            disabled={noTransport}
            onClick={() => send(play.running ? "pause" : "play")}
          >
            {play?.running ? <Pause /> : <Play />}
            {play?.running ? "暂停回放" : "播放"}
          </B>
          <B disabled={noTransport} onClick={()=>send("restart")}>从头重播</B>
          <select
            aria-label="播放速度"
            disabled={noTransport}
            value={play?.rate || 1}
            onChange={(e) => send("rate", { value: +e.target.value })}
          >
            {[0.25, 0.5, 1, 2].map((n) => (
              <option key={n} value={n}>
                {n}×
              </option>
            ))}
          </select>
          <B
            disabled={noTransport}
            aria-pressed={!!play?.loop}
            onClick={() => send("loop", { value: !play.loop })}
          >
            循环
          </B>
          <details className="watchLink">
            <summary>
              <LinkSimple />
              裁判观看地址
            </summary>
            {obs && <p>场内电脑从已配对的评分席或裁判长页面点「观看同步回放」。</p>}
            <a href={watch.href} target="_blank" rel="noreferrer">
              {obs ? "本机预览裁判观看页" : watch.href}
            </a>
          </details>
        </div></>}
      </div>
      {obs && <ObsCapture latestClip={data?.clips.find(c=>c.attempt===attempt)} meta={meta} recording={rec} cameraBusy={data?.cameraBusy} disabled={disabled} send={send} onStatus={setObsStatus}/>}
      <div className="replayTools">
        {!obs && <B
          kind="primary"
          disabled={
            disabled ||
            (!rec && (archived || data?.cameraBusy)) ||
            rec?.status === "正在保存"
          }
          onClick={() =>
            rec
              ? send("stop", { id: rec.id })
              : send("start", {
                  meta,
                  source: {
                    mode: source,
                    input: source === "rtsp" ? rtsp : device,
                  },
                })
          }
        >
          {rec ? <Stop /> : <Circle weight="fill" />}
          {rec ? "停止并保存 " + replayTarget(rec) : "录制 " + meta.target}
        </B>
        }{(!obs || (meta.history==="1" && !rec)) && <B disabled={disabled || archived || !meta.attempt} onClick={() => pick.current.click()}>
          <UploadSimple />
          导入本跳录像
        </B>}
        <input
          ref={pick}
          type="file"
          hidden
          accept=".mp4,.mov,.webm,.mkv"
          onChange={(e) => {
            upload(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        {!obs && <details className="captureSettings">
          <summary>视频源</summary>
          <select
            aria-label="录制来源"
            disabled={!!rec}
            value={source}
            onChange={(e) => sourceTo(e.target.value)}
          >
            <option value="device">本机摄像头／采集卡</option>
            <option value="rtsp">网络摄像机 RTSP</option>
          </select>
          <label>
            {source === "rtsp"
              ? "摄像机 RTSP 地址"
              : "Mac 设备编号／Windows 设备名"}
            <input
              value={source === "rtsp" ? rtsp : device}
              disabled={!!rec}
              onChange={(e) =>
                (source === "rtsp" ? setRtsp : setDevice)(e.target.value)
              }
              placeholder={
                source === "rtsp" ? "rtsp://摄像机地址/视频流" : "Mac 默认 0"
              }
            />
          </label>
        </details>}
      </div>
      {rec && (
        <p className="replayNotice">
          {rec.status} · {rec.label} · {clock((data.now - rec.since) / 1000)}
        </p>
      )}
      {data?.cameraBusy && (
        <p className="replayNotice">另一场比赛正在使用采集设备。</p>
      )}
      <details className="clipLibrary">
        <summary>查找本场录像</summary>
        <div>
          <strong>录像列表</strong>
          <select
            aria-label="录像范围"
            value={scope}
            onChange={(e) => scopeTo(e.target.value)}
          >
            <option>本跳</option>
            <option>本场</option>
          </select>
        </div>
        {clips.length ? (
          <ul>
            {clips.map((c) => (
              <li key={c.id}>
                <button
                  disabled={disabled}
                  aria-pressed={clip?.id === c.id}
                  onClick={() => send("replay", { id: c.id })}
                >
                  <Play />
                  <span>
                    {c.label}
                    <small>
                      {new Date(c.created).toLocaleTimeString("zh-CN")}
                    </small>
                  </span>
                  <b>{clock(c.duration)}</b>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p>{scope}暂无录像</p>
        )}
      </details>
      {(busy || msg || data?.notice || !online || !master) && (
        <p className="replayNotice" role="status">
          {busy
            ? "正在处理…"
            : msg ||
              (!online
                ? location.protocol === "file:"
                  ? "录像需打开计分主机版。"
                  : "正在连接计分回放服务…"
                : !master
                  ? "请在计分主机操作回放。"
                  : data?.notice)}{" "}
          {location.protocol === "file:" && (
            <a href="http://127.0.0.1:4273/">打开主机版</a>
          )}
        </p>
      )}
    </Card>
  );
}
