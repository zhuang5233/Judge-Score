import React, { useState } from "react";
import {
  B,
  Field,
  Table,
  Tag,
  Card,
  download,
  rowGame,
  projects,
} from "./common";
const id = () => crypto.randomUUID();
export const eventKey = (s) => s.eventId || "legacy-current";
export const creationDraft = (s) =>
  s.newEventDraft ||
  (s.draft?.eventId && s.draft.eventId !== eventKey(s) ? s.draft : null);
const payload = (s) => {
  const { library, backupDates, ...data } = s;
  return structuredClone(data);
};
function replaceActive(s, event) {
  const library = s.library || {},
    dates = s.backupDates || {};
  for (const k of Object.keys(s)) delete s[k];
  Object.assign(s, event, { library, backupDates: dates });
}
function park(s) {
  s.library ??= {};
  s.library[eventKey(s)] = payload(s);
}
export function beginEvent(s, draft) {
  if (draft.eventId === eventKey(s)) return;
  if (!draft.eventId) return;
  park(s);
  const previous = s.library[eventKey(s)];
  delete previous.newEventDraft;
  if (previous.draft?.eventId === draft.eventId) previous.draft = null;
  const games = projects.map((_, i) => {
    const g = rowGame(i);
    return {
      ...g,
      index: 0,
      member: 0,
      members: [null, null, null],
      cards: g.cards.map(() => null),
    };
  });
  replaceActive(s, {
    eventId: draft.eventId,
    title: draft.title,
    project: 0,
    logs: [],
    games,
    office: {},
    rules: {},
    versions: [],
    draft: null,
  });
}
function valid(v) {
  return (
    !!v &&
    typeof v.title === "string" &&
    v.title.trim() &&
    v.office &&
    typeof v.office === "object" &&
    v.rules &&
    typeof v.rules === "object" &&
    Array.isArray(v.logs) &&
    Array.isArray(v.versions) &&
    [0, 1, 2].includes(v.project) &&
    Array.isArray(v.games) &&
    v.games.length === 3 &&
    v.games.every(
      (g) =>
        g &&
        Array.isArray(g.cards) &&
        [5, 7].includes(g.cards.length) &&
        Array.isArray(g.history) &&
        Array.isArray(g.members) &&
        Array.isArray(g.flags) &&
        Number.isInteger(g.index) &&
        g.index >= 0 &&
        g.index < 6,
    )
  );
}
export function EventLibrary({ state, change, toast, go }) {
  const [query, Q] = useState(""),
    [scope, S] = useState("全部"),
    [season, Y] = useState("全部赛季"),
    [chosen, C] = useState([]),
    [incoming, I] = useState(null),
    [err, E] = useState("");
  const active = eventKey(state),
    events = [
      [active, state],
      ...Object.entries(state.library || {}).filter(([key]) => key !== active),
    ];
  const info = (e) => e.rules.event || {},
    seasonOf = (e) =>
      info(e).facts?.season || info(e).date?.slice(0, 4) || "未登记";
  const filtered = events.filter(
    ([k, v]) =>
      (season === "全部赛季" || seasonOf(v) === season) &&
      (scope === "全部" || (scope === "已归档") === Boolean(v.archived)) &&
      [v.title, info(v).date, info(v).venue, info(v).facts?.number]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  function open(k) {
    if (k === active) return;
    change((s) => {
      const target = s.library[k];
      park(s);
      delete s.library[k];
      replaceActive(s, { ...target, eventId: k });
    }, "打开赛事");
    C([]);
    toast("已切换赛事");
  }
  function backup(keys) {
    const list = events.filter(([k]) => keys.includes(k));
    if (!list.length) return;
    const at = new Date().toISOString();
    download(
      "空中技巧赛事备份-" + at.slice(0, 10) + ".json",
      JSON.stringify({
        format: "aerial-event-library",
        version: 1,
        created: at,
        events: list.map(([k, v]) => ({ ...payload(v), eventId: k })),
      }),
      "application/json",
    );
    change(
      (s) => {
        s.backupDates ??= {};
        keys.forEach((k) => (s.backupDates[k] = at));
      },
      "导出 " + list.length + " 场比赛备份",
    );
    toast("已生成备份文件");
  }
  async function read(file) {
    I(null);
    E("");
    try {
      const b = JSON.parse(await file.text());
      if (
        b.format !== "aerial-event-library" ||
        b.version !== 1 ||
        !Array.isArray(b.events) ||
        !b.events.length ||
        !b.events.every(valid)
      )
        throw Error();
      I(b.events);
    } catch {
      E("无法导入：文件格式、版本或赛事数据无效。现有赛事已保留。");
    }
  }
  return (
    <Card title="赛事库" extra={<Tag tone="stone">{events.length} 场</Tag>}>
      <div className="toolbar">
        <input
          aria-label="搜索赛事"
          placeholder="赛事名称、地点、日期或编号"
          value={query}
          onChange={(e) => Q(e.target.value)}
        />
        <select
          aria-label="赛季"
          value={season}
          onChange={(e) => Y(e.target.value)}
        >
          {["全部赛季", ...new Set(events.map(([, v]) => seasonOf(v)))].map(
            (x) => (
              <option key={x}>{x}</option>
            ),
          )}
        </select>
        <select
          aria-label="归档状态"
          value={scope}
          onChange={(e) => S(e.target.value)}
        >
          {["全部", "未归档", "已归档"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <B
          kind="primary"
          onClick={() => {
            if (creationDraft(state)) return go("新建比赛");
            change(
              (s) =>
                (s.newEventDraft = {
                  eventId: id(),
                  title: "",
                  venue: "",
                  date: "",
                  scope: "正式",
                  groups: [],
                }),
            );
            go("新建比赛");
          }}
        >
          {creationDraft(state) ? "继续建赛草稿" : "新建比赛"}
        </B>
      </div>
      <div className="toolbar">
        <B
          disabled={!filtered.length}
          onClick={() => C(filtered.map(([k]) => k))}
        >
          选择筛选结果
        </B>
        <B disabled={!chosen.length} onClick={() => backup(chosen)}>
          导出所选备份（{chosen.length}）
        </B>
        <B onClick={() => backup(events.map(([k]) => k))}>导出全部备份</B>
        <label className="fileButton">
          从备份恢复
          <input
            type="file"
            accept=".json"
            onChange={(e) => {
              if (e.target.files[0]) read(e.target.files[0]);
              e.target.value = "";
            }}
          />
        </label>
      </div>
      {err && (
        <p className="notice" role="alert">
          {err}
        </p>
      )}
      {incoming && (
        <div className="notice">
          <strong>恢复预览 · {incoming.length} 场</strong>
          <p>{incoming.map((v) => v.title).join("、")}</p>
          <B
            onClick={() => {
              change((s) => {
                s.library ??= {};
                incoming.forEach((v) => {
                  const key = id();
                  const copy = payload(v);
                  copy.eventId = key;
                  copy.title += "（恢复副本）";
                  copy.archived = true;
                  if (copy.rules.event) copy.rules.event.eventId = key;
                  if (copy.draft?.eventId === eventKey(v))
                    copy.draft.eventId = key;
                  if (copy.newEventDraft) copy.newEventDraft.eventId = id();
                  else if (copy.draft?.eventId && copy.draft.eventId !== key)
                    copy.draft.eventId = id();
                  s.library[key] = copy;
                });
              }, "导入备份为独立副本");
              I(null);
              toast("恢复副本已加入赛事库");
            }}
          >
            恢复为独立副本
          </B>{" "}
          <B onClick={() => I(null)}>取消</B>
        </div>
      )}
      <Table
        headers={[
          "选择",
          "赛事／编号",
          "赛季",
          "日期与地点",
          "状态",
          "最近导出备份",
          "管理",
        ]}
        rows={filtered.map(([k, v]) => [
          <input
            aria-label={"选择 " + v.title}
            type="checkbox"
            checked={chosen.includes(k)}
            onChange={(e) =>
              C(
                e.target.checked
                  ? [...chosen, k]
                  : chosen.filter((x) => x !== k),
              )
            }
          />,
          <strong>
            {v.title}
            <small>{info(v).facts?.number}</small>
          </strong>,
          seasonOf(v),
          [info(v).date, info(v).venue].filter(Boolean).join(" · ") || "—",
          k === active
            ? v.archived
              ? "当前 · 已归档"
              : "当前打开"
            : v.archived
              ? "已归档"
              : "未归档",
          state.backupDates?.[k]
            ? new Date(state.backupDates[k]).toLocaleString("zh-CN")
            : "尚未导出",
          <div className="toolbar">
            <B onClick={() => backup([k])}>导出备份</B>
            {k !== active && <B onClick={() => open(k)}>打开</B>}
            <B
              onClick={() =>
                change(
                  (s) => {
                    (k === active ? s : s.library[k]).archived = !v.archived;
                  },
                  v.archived ? "取消归档" : "归档赛事",
                )
              }
            >
              {v.archived ? "取消归档" : "归档"}
            </B>
          </div>,
        ])}
      />
      {!filtered.length && <p>没有符合条件的赛事。</p>}
    </Card>
  );
}
