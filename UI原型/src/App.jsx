import {Athletes} from "./Athletes";
import { saveEvents } from "./eventStorage";
import React, { useState, useEffect, useRef } from "react";
import {
  Mountains,
  SlidersHorizontal,
  FlagBanner,
  UsersThree,
  Path,
  Table as GridTable,
  Printer,
  Plugs,
  ClockCounterClockwise,
  ArrowsLeftRight,
  CaretDown,
  CaretRight,
  Broadcast,
  Monitor,
  ShieldCheck,
  X,
  List,
  ClipboardText,
  ProjectorScreen,
  UserCircle,
  Gauge,
  CheckCircle,
} from "@phosphor-icons/react";
import {
  projects,
  rowGame,
  time,
  B,
  Stamp,
  activeGroup,
  samples,
  calc,
  people,
  entrants,
} from "./common";
import { ReplayLink } from "./Replay";
import { Live } from "./Live";
import { Setup } from "./Setup";
import { Office, Reports } from "./Office";
import { Support } from "./Support";
import { EventLibrary, eventKey } from "./EventLibrary";

const nav = [
  [
    "现场运行",
    [
      ["控制台", SlidersHorizontal],
      ["排名与晋级", GridTable],
    ],
  ],
  ["全部赛事", [["赛事库与备份", ClockCounterClockwise]]],
  [
    "当前赛事",
    [
      ["本场资料与规则", FlagBanner],
      ["运动员管理", UsersThree],
      ["动作与出场单", Path],
    ],
  ],
  [
    "成绩与保障",
    [
      ["成绩册与发布", Printer],
      ["设备与主备机", Plugs],
      ["操作记录", ClockCounterClockwise],
    ],
  ],
];
const roles = ["管理员", "评分裁判", "裁判长", "播报员／大屏"];
const rolePages = ["控制台", "裁判打分", "裁判长核分", "播报视图"];
const landing = {
  chief: [2, "裁判长核分"],
  broadcast: [3, "播报视图"],
  judge: [1, "裁判打分"],
  events: [0, "赛事库与备份"],
  setup: [0, "本场资料与规则"],
  reports: [0, "成绩册与发布"],
};
const initial = landing[location.hash.slice(1)] || [0, "控制台"];
const start = {
  project: 0,
  games: projects.map((_, i) => rowGame(i)),
  title: "全国空中技巧邀请赛",
  logs: [],
  versions: [
    {
      id: "sample-opening",
      p: 0,
      name: people[0][0],
      bib: entrants[0][2],
      code: "bFdFdF",
      dd: "5.1000",
      phase: "资格赛",
      group: "男子个人",
      rev: 1,
      when: "09:00",
      cards: samples,
      score: calc({ ...rowGame(0), cards: samples }, 0),
    },
  ],
  office: {},
  rules: {},
  draft: null,
};
export function App({ initialState }) {
  const [state, S] = useState(initialState || start),
    [page, P] = useState(initial[1]),
    [role, R] = useState(initial[0]),
    [switcher, Sw] = useState(false),
    [side, Side] = useState(false),
    [message, M] = useState(""),
    [modal, D] = useState(null),
    [clock, C] = useState(time());
  const timer = useRef();
  const p = state.project,
    g = state.games[p];
  useEffect(() => {
    saveEvents(state).catch(() =>
      M("本地存储失败。请在赛事库导出备份，再检查剩余空间。"),
    );
  }, [state]);
  useEffect(() => {
    const navigate = () => {
      const [nextRole, nextPage] = landing[location.hash.slice(1)] || [
        0,
        "控制台",
      ];
      R(nextRole);
      P(nextPage);
      Side(false);
      Sw(false);
      D(null);
    };
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  useEffect(() => {
    let n = setInterval(() => C(time()), 1000);
    return () => clearInterval(n);
  }, []);
  const go = (x) => {
    P(x);
    Side(false);
    D(null);
  };
  const toast = (x) => {
    M(x);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => M(""), 3500);
  };
  function change(fn, note) {
    if (state.archived && page !== "赛事库与备份" && page !== "新建比赛") {
      toast("赛事已归档，请先到赛事库取消归档");
      return;
    }

    S((old) => {
      const next = structuredClone(old);
      fn(next);
      if (note) next.logs.unshift([time(), roles[role], note, projects[p]]);
      return next;
    });
  }
  const update = (fn, note) => change((s) => fn(s.games[p]), note);
  const swap = (i) => {
    R(i);
    go(rolePages[i]);
    Sw(false);
  };
  const active = activeGroup(state, p);
  function selectGroup(name) {
    change((s) => {
      const previous = activeGroup(s, p);
      if (!previous || previous.name === name) return;
      s.groupArchive ??= {};
      const before = JSON.stringify([p, previous.name]),
        after = JSON.stringify([p, name]);
      const keys = [
        "list" + p,
        "list" + p + "ver",
        "action" + p,
        "teams" + p,
        "facts" + p,
      ];
      s.groupArchive[before] = {
        game: s.games[p],
        fields: Object.fromEntries(keys.map((k) => [k, s.office[k]])),
        reports: (s.office.reports || []).filter((v) => v.p === p),
        versions: s.versions.filter((v) => v.p === p),
      };
      const cached = s.groupArchive[after];
      s.games[p] = cached?.game || rowGame(p);
      for (const key of keys) s.office[key] = cached?.fields?.[key];
      s.office.reports = [
        ...(s.office.reports || []).filter((v) => v.p !== p),
        ...(cached?.reports || []),
      ];
      s.versions = [
        ...s.versions.filter((v) => v.p !== p),
        ...(cached?.versions || []),
      ];
      s.groupNames = { ...s.groupNames, [p]: name };
      s.rules.active[p] = activeGroup(s, p).rounds;
    }, "切换项目组别 " + name);
  }
  const ctx = {
    state,
    p,
    g,
    active,
    role,
    go,
    change,
    update,
    toast,
    dialog: (title, body) => D({ title, body }),
    close: () => D(null),
    swap,
  };
  useEffect(() => {
    const esc = (e) => {
      if (e.key === "Escape") {
        D(null);
        Sw(false);
        Side(false);
      }
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);

  const selectors = (
    <div className="selectors">
      {[1, 2].includes(role) && <ReplayLink event={eventKey(state)} />}
      {role === 0 &&
      ["赛事库与备份", "新建比赛"].includes(page) ? null : role === 0 ? (
        <label className="project">
          <small>当前项目</small>
          <select
            aria-label="当前项目"
            value={p}
            onChange={(e) =>
              change((s) => (s.project = Number(e.target.value)))
            }
          >
            {projects.map(
              (x, i) =>
                (!state.rules.event ||
                  state.rules.event.groups.some((v) => v.kind === i)) && (
                  <option key={x} value={i}>
                    {x}
                  </option>
                ),
            )}
          </select>
        </label>
      ) : (
        <B onClick={() => Sw(true)}>
          <ArrowsLeftRight />
          切换演示岗位
        </B>
      )}
      {role === 0 && !["赛事库与备份", "新建比赛"].includes(page) && active && (
        <label className="project">
          组别{" "}
          <select
            value={active.name}
            onChange={(e) => selectGroup(e.target.value)}
          >
            {state.rules.event.groups
              .filter((v) => v.kind === p)
              .map((v) => (
                <option key={v.name}>{v.name}</option>
              ))}
          </select>
        </label>
      )}
    </div>
  );
  return (
    <div
      className={
        "app " + (role >= 2 ? "terminal " : "") + (side ? "openNav" : "")
      }
    >
      <aside>
        <div className="brand">
          <b>
            <Mountains size={32} weight="duotone" />
          </b>
          <div>
            空中技巧<small>赛事计分系统</small>
          </div>
        </div>
        <div className="eventlabel">当前赛事</div>
        <div className="eventbox">
          <FlagBanner weight="fill" />
          <div>
            {state.title}
            <small>
              {state.rules.event?.facts?.season ||
                state.rules.event?.date?.slice(0, 4) ||
                "2026—2027"}{" "}
              赛季
            </small>
          </div>
        </div>
        <nav>
          {(role === 0
            ? nav
            : [
                [
                  "岗位终端",
                  [
                    [
                      rolePages[role],
                      [Monitor, ClipboardText, ShieldCheck, ProjectorScreen][
                        role
                      ],
                    ],
                  ],
                ],
              ]
          ).map(([name, items]) => (
            <div key={name}>
              <label>{name}</label>
              {items.map(([text, Icon]) => (
                <button
                  className={page === text ? "active" : ""}
                  key={text}
                  onClick={() => go(text)}
                >
                  <Icon size={19} />
                  {text}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="profile">
          <button onClick={() => Sw(true)}>
            <UserCircle size={31} />
            <span>
              {roles[role]}
              <small>演示岗位切换</small>
            </span>
            <ArrowsLeftRight size={16} />
          </button>
        </div>
      </aside>
      <main>
        <div className="topbar">
          <div>
            <button
              className="mobileMenu"
              onClick={() => Side(!side)}
              aria-label="展开菜单"
            >
              <List />
            </button>
            赛事工作台 <CaretRight size={12} />
            <strong>{state.title}</strong>
          </div>
          <div>
            <Stamp>场内局域网 · 模拟</Stamp>
            <i />
            <time>{clock}</time>
          </div>
        </div>
        <div className="workspace">
          {page !== "控制台" && <div className="contextBar">{selectors}</div>}
          {[
            "控制台",
            "裁判打分",
            "裁判长核分",
            "播报视图",
            "排名与晋级",
          ].includes(page) ? (
            <Live
              key={page + p + (active?.name || "")}
              {...ctx}
              page={page}
              selectors={selectors}
            />
          ) : page === "赛事库与备份" ? (
            <EventLibrary {...ctx} />
          ) : ["本场资料与规则", "新建比赛"].includes(page) ? (
            <Setup
              key={page + eventKey(state)}
              {...ctx}
              creating={page === "新建比赛"}
            />
          ) : page === "成绩册与发布" ? (
            <Reports key={p + (active?.name || "")} {...ctx} />
          ) : page === "运动员管理" ? (
            <Athletes key={eventKey(state)+p+(active?.name || "")} {...ctx}/>
          ) : page === "动作与出场单" ? (
            <Office
              key={page + p + (active?.name || "")}
              page={page}
              {...ctx}
            />
          ) : (
            <Support key={page} page={page} {...ctx} />
          )}
        </div>
      </main>
      {switcher && (
        <div className="overlay">
          <div role="dialog" aria-label="切换演示岗位" className="modal small">
            <header>
              <h2>切换演示岗位</h2>
              <button aria-label="关闭" onClick={() => Sw(false)}>
                <X />
              </button>
            </header>
            <p>选定岗位后，仅显示该岗位的操作。</p>
            {roles.map((v, i) => (
              <button key={v} className="roleChoice" onClick={() => swap(i)}>
                {v}
                <CaretRight />
              </button>
            ))}
          </div>
        </div>
      )}
      {modal && (
        <div className="overlay">
          <div className="modal" role="dialog" aria-label={modal.title}>
            <header>
              <h2>{modal.title}</h2>
              <button aria-label="关闭" onClick={() => D(null)}>
                <X />
              </button>
            </header>
            {modal.body}
          </div>
        </div>
      )}
      {message && (
        <div role="status" className="toast">
          <CheckCircle weight="fill" />
          {message}
        </div>
      )}
    </div>
  );
}
