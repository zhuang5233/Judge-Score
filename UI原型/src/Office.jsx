import {athleteRows} from "./Athletes";
import { factsRows, FactsEditor, roundFacts, factsForReport } from "./EventFacts";
import React, { useState } from "react";
import * as XLSX from "xlsx";
import {
  Plus,
  DownloadSimple,
  Printer,
  ArrowRight,
  Plugs,
  ShieldCheck,
  ClockCounterClockwise,
  CheckCircle,
  ArrowsClockwise,
  FileText,
} from "@phosphor-icons/react";
import {
  projects,
  people,
  entrants,
  currentResult,
  isStatus,
  isScore,
  activeGroup,
  actionFields,
  syncFields,
  parts,
  calc,
  Field,
  Card,
  Table,
  Tag,
  Tabs,
  B,
  Form,
  time,
  download,
} from "./common";
export function Office(ctx) {
  const { page, p, state, change, dialog, close, toast, g } = ctx,
    [tab, T] = useState(0);
  const key = "list" + p,
    decl = state.office["action" + p] || [],
    order = state.office[key] || people[p].map((_, i) => i);
  function form(title, fields, save, label) {
    dialog(
      title,
      <Form
        fields={fields}
        submit={(v) => {
          save(v);
          close();
          toast("已保存");
        }}
        label={label}
      />,
    );
  }
  return (
    <>
      <Tabs items={["动作申报","抽签与出场单","DD 动作库","开赛检查"]} value={tab} set={T}/>
      <Card title={["申报动作与实际动作","分轮出场单","难度系数版本","开轮前核对"][tab]} extra={<Tag tone="stone">{projects[p]}</Tag>}>
        {tab === 0 ? (
          <>
            <div className="toolbar">
              <B
                kind="primary"
                onClick={() =>
                  form(
                    "记录动作申报或临场变更",
                    [
                      ["name", "参赛单位", people[p][g.index], people[p]],
                      ["code", "申报动作代码", "bFdFdF"],
                      ["actual", "实际动作代码", "bFdFdF"],
                      ["jump", "轮次／跳次", "资格赛 / 第 1 跳"],
                      ["ramp", "跳台及 DD 栏", "三周台 / 男"],
                      ["dd", "本跳 DD", "5.1000"],
                      ["why", "登记依据（选填）", "", null, false],
                    ],
                    (v) =>
                      change((s) => {
                        s.office["action" + p] = [v, ...decl];
                        if (v.name === people[p][g.index] && !g.confirmed) {
                          s.games[p].code = v.actual;
                          s.games[p].dd = v.dd;
                          s.games[p].ramp = v.ramp;
                        }
                      }, "动作登记 " + v.name),
                  )
                }
              >
                <Plus />
                登记动作
              </B>
            </div>
            <Table
              headers={["参赛单位", "跳次", "申报", "实际", "跳台", "DD"]}
              rows={decl.map((x) => [
                x.name,
                x.jump,
                x.code,
                x.actual,
                x.ramp,
                x.dd,
              ])}
            />
            {!decl.length && (
              <p>
                本跳已载入演示动作 {g.code}，DD {g.dd}。临场变更另存记录。
              </p>
            )}
          </>
        ) : tab === 1 ? (
          <>
            <div className="toolbar">
              <B
                onClick={() => {
                  let o = order.slice();
                  for (let i = o.length - 1; i > 0; i--) {
                    let j = Math.floor(Math.random() * (i + 1));
                    [o[i], o[j]] = [o[j], o[i]];
                  }
                  change((s) => (s.office[key] = o), "保存抽签预览");
                }}
              >
                自动抽签预览
              </B>
              <B
                onClick={() =>
                  dialog(
                    "录入外部抽签结果",
                    <Form
                      fields={[
                        [
                          "seq",
                          "按顺序填写全部号码布，以空格隔开",
                          order.map((i) => entrants[i][2]).join(" "),
                        ],
                      ]}
                      submit={(v) => {
                        const list = v.seq
                          .trim()
                          .split(/\s+/)
                          .map((n) => entrants.findIndex((x) => x[2] === n));
                        if (
                          list.length !== 6 ||
                          new Set(list).size !== 6 ||
                          list.includes(-1)
                        )
                          return toast("须填写 6 个不同的有效号码布");
                        change(
                          (s) => (s.office[key] = list),
                          "导入外部抽签顺序",
                        );
                        close();
                      }}
                    />,
                  )
                }
              >
                外部抽签
              </B>
              <B
                kind="primary"
                onClick={() => {
                  change(
                    (s) =>
                      (s.office[key + "ver"] =
                        (s.office[key + "ver"] || 0) + 1),
                    "发布出场单",
                  );
                  toast("已发布出场单");
                }}
              >
                发布出场单
              </B>
            </div>
            <Table
              headers={["顺序", "号码", "出场单位", "代表单位", "版本"]}
              rows={order.map((i, j) => [
                j + 1,
                entrants[i][2],
                people[p][i],
                entrants[i][1],
                state.office[key + "ver"]
                  ? "v" + state.office[key + "ver"]
                  : "草稿",
              ])}
            />
          </>
        ) : tab === 2 ? (
          <>
            <Table
              headers={["代码（区分大小写）", "男子 DD", "女子 DD", "来源版本"]}
              rows={[
                ["bFdFdF", "5.1000", "5.4060", "FIS · 2023-06-23"],
                ...(state.office.dd || []).map((x) => [
                  x.code,
                  x.m,
                  x.f,
                  x.source,
                ]),
              ]}
            />
            <B
              onClick={() =>
                form(
                  "登记 DD 版本条目",
                  [
                    ["code", "动作代码", ""],
                    ["m", "男子 DD", ""],
                    ["f", "女子 DD", ""],
                    ["source", "来源文件及版本", ""],
                  ],
                  (v) =>
                    change(
                      (s) => (s.office.dd = [...(s.office.dd || []), v]),
                      "登记 DD " + v.code,
                    ),
                )
              }
            >
              登记版本条目
            </B>
          </>
        ) : (
          <>
            <Table
              headers={["核对内容", "结果"]}
              rows={[
                ["规则版本", state.rules.event ? "已锁定" : "演示赛事预置规则"],
                ["当前动作与 DD", g.code + " / " + g.dd],
                ["本跳席位", g.cards.length + " 个逻辑席"],
                ["本轮身份与名单", "按名册核验"],
                ["终端状态", "本机演示"],
                ["晋级边界", "按组别规则处理"],
              ]}
            />
            <B
              onClick={() =>
                change((s) => (s.office.check = time()), "完成赛前检查")
              }
            >
              {state.office.check
                ? "已记录 " + state.office.check
                : "记录本次检查"}
            </B>
          </>
        )}
      </Card>
    </>
  );
}
const reportNames = ["个人分轮成绩", "混团分轮成绩", "双人同步分轮成绩"];
function paperRows(doc) {
  if (doc.type === "出场单")
    return [
      ["顺序", "号码", "参赛单位", "代表单位"],
      ...doc.order.map((i, j) => [
        j + 1,
        entrants[i][2],
        people[doc.p][i],
        entrants[i][1],
      ]),
    ];
  if (doc.type === "规则摘要")
    return [
      ["组别", "轮次", "跳数", "晋级"],
      ...doc.rounds.map((r) => [
        projects[doc.p],
        r.name,
        r.jumps,
        r.mode + " " + (r.quota || ""),
      ]),
    ];
  if (doc.type === "总成绩")
    return [
      ["名次", "参赛单位", "跳分", "状态"],
      ...doc.results.map((x) => [
        isScore(x.score)
          ? 1 +
            doc.results.findIndex(
              (v) => isScore(v.score) && Number(v.score) === Number(x.score),
            )
          : "—",
        x.name,
        x.score,
        isStatus(x.score) ? x.score : "已确认",
      ]),
    ];
  if (doc.type === "附页")
    return [
      ["栏目", "记录"],
      ...factsRows(doc.facts),
      ...(doc.officials && doc.officials !== "待登记"
        ? [["赛事官员补充", doc.officials]]
        : []),
      ...(doc.weather && doc.weather !== "待登记"
        ? [["场地天气补充", doc.weather]]
        : []),
      ["状态图例", "DNS 未出发 / DNF 未完成 / DSQ 取消资格"],
    ];
  const g = doc.game,
    labels = doc.p === 2 ? [...actionFields, ...syncFields] : actionFields;
  return [
    ["分项", ...g.cards.map((_, i) => "J" + (i + 1)), "计入值"],
    ...labels.map((l) => {
      const v = g.cards.map((r, i) => r?.[parts(g, doc.p)[i].indexOf(l)]);
      const sorted = v.map((v, i) => [v, i]).sort((a, b) => a[0] - b[0]);
      const complete = v.every((x) => x != null) && doc.p !== 2;
      return [
        l,
        ...v.map((x, i) =>
          x == null
            ? "—"
            : (complete && [sorted[0][1], sorted.at(-1)[1]].includes(i)
                ? "~"
                : "") + x.toFixed(1),
        ),
        complete
          ? sorted
              .slice(1, -1)
              .reduce((s, x) => s + x[0], 0)
              .toFixed(1)
          : "—",
      ];
    }),
    [
      "合计",
      ...g.cards.map((r) =>
        r ? r.reduce((a, b) => a + b, 0).toFixed(1) : "—",
      ),
      isStatus(g.status) ? g.status : calc(g, doc.p) || "—",
    ],
  ];
}
function ReportFacts({ value, save }) {
  const [v, set] = useState(value);
  return (
    <>
      <FactsEditor value={v} onChange={set} />
      <B kind="primary" onClick={() => save(v)}>
        保存赛事报表资料
      </B>
    </>
  );
}
function Sheet({ doc }) {
  let rows = paperRows(doc);
  const { schedule, weather } = roundFacts(doc.facts, doc.group, doc.phase);
  return (
    <article className="paper">
      <div className="paperTop">
        自由式滑雪 · 空中技巧<b>{["AE", "AET", "AES"][doc.p]}</b>
      </div>
      <h2>{doc.title}</h2>
      <h3>
        {doc.type === "分轮成绩" ? reportNames[doc.p] : doc.type}　{doc.phase}
      </h3>
      <p>
        {projects[doc.p]}　｜　{doc.version}　｜　{doc.when}
      </p>
      <p>
        {[
          doc.city,
          doc.venue,
          schedule?.[2] || doc.date,
          [schedule?.[3] || doc.facts?.start, schedule?.[4] || doc.facts?.end]
            .filter(Boolean)
            .join("–"),
        ]
          .filter(Boolean)
          .join("　·　")}
      </p>
      {doc.type === "分轮成绩" && doc.athlete && (
        <p>
          {[
            doc.athlete.unit,
            doc.athlete.fis && "FIS " + doc.athlete.fis,
            doc.athlete.birthYear && "出生年 " + doc.athlete.birthYear,
          ]
            .filter(Boolean)
            .join("　")}
        </p>
      )}
      <div className="paperMeta">
        {doc.type === "分轮成绩"
          ? doc.name +
            "　号码 " +
            doc.bib +
            "　动作 " +
            doc.game.code +
            "　DD " +
            doc.game.dd
          : "项目组别　" + projects[doc.p]}
      </div>
      <Table
        headers={rows[0]}
        rows={rows
          .slice(1)
          .map((r) =>
            r.map((v) =>
              String(v).startsWith("~") ? <del>{v.slice(1)}</del> : v,
            ),
          )}
      />
      {doc.p === 1 && doc.type === "分轮成绩" && (
        <p>
          成员计入成绩　
          {doc.game.members
            .map(
              (v, i) =>
                "成员 " +
                (i + 1) +
                " / " +
                ((i === doc.game.member && doc.game.confirmed
                  ? isStatus(doc.game.status)
                    ? doc.game.status
                    : calc(doc.game, 1)
                  : v) ?? "待跳"),
            )
            .join("　")}
        </p>
      )}
      {doc.p === 2 && doc.type === "分轮成绩" && (
        <p>A 左台 / B 右台　{doc.name}　同步席五项独立记录</p>
      )}
      {doc.type === "分轮成绩" && doc.facts && (
        <div className="reportSupplement">
          {["仲裁委员会", "赛事官员", "评分裁判", "场地技术数据"].map(
            (section) => {
              const selected = factsRows(doc.facts).filter(
                (row) => row[0] === section,
              );
              return (
                selected.length > 0 && (
                  <section key={section}>
                    <b>{section}</b>
                    {selected.map((row, i) => (
                      <div key={i}>{row[1]}</div>
                    ))}
                  </section>
                )
              );
            },
          )}
          {weather && (
            <section>
              <b>现场天气</b>
              <div>
                {weather
                  .slice(2)
                  .map(
                    (x, i) =>
                      x &&
                      [
                        "测量 ",
                        "天气 ",
                        "气温 °C ",
                        "雪温 °C ",
                        "风向 ",
                        "风速 " + (doc.facts.windUnit || "km/h") + " ",
                      ][i] + x,
                  )
                  .filter(Boolean)
                  .join("　")}
              </div>
            </section>
          )}
        </div>
      )}
      {doc.signature && (
        <p className="sign">技术代表 __________　裁判长 __________</p>
      )}
      <footer>
        赛事编号 {doc.facts?.number || "—"}　制表 {doc.when}
        <span>第 1 页</span>
      </footer>
    </article>
  );
}
export function Reports({ state, p, g, change, toast, dialog, close }) {
  const [type, Y] = useState("分轮成绩"),
    [tab, T] = useState(0),
    [sig, Q] = useState(false),
    [saved, H] = useState(null);
  const files = (state.office.reports || []).filter((x) => x.p === p);
  const athlete = athleteRows(state,p).rows.find(
    (x) => x.name === people[p][g.index],
  );
  const eventFacts = state.rules.event?.facts || state.office.reportFacts || {};
  const group = activeGroup(state,p);
  const phase = group?.rounds[0]?.name || "资格赛";
  const live = {
    athlete: athlete
      ? { unit: athlete.unit, fis: athlete.fis, birthYear: athlete.birthYear }
      : null,
    title: state.title,
    facts: factsForReport(eventFacts,group,phase),
    date: state.rules.event?.date,
    venue: state.rules.event?.venue,
    city: state.rules.event?.facts?.city,
    group:
      activeGroup(state, p)?.name || ["男子个人", "混合团体", "男子双人"][p],
    p,
    game: g,
    name: people[p][g.index],
    bib: entrants[g.index][2],
    phase,
    type,
    signature: sig,
    version: "预览稿",
    when: "本场",
    order: state.office["list" + p] || [0, 1, 2, 3, 4, 5],
    rounds: state.rules.active?.[p] || [
      { name: "资格赛", jumps: 1, mode: "按名次录取", quota: 4 },
    ],
    results: [
      ...g.history,
      ...(currentResult(g, p) != null
        ? [{ name: people[p][g.index], score: currentResult(g, p) }]
        : []),
    ].sort(
      (a, b) =>
        Number(isScore(b.score)) - Number(isScore(a.score)) ||
        (isScore(a.score) && isScore(b.score)
          ? Number(b.score) - Number(a.score)
          : 0),
    ),
    weather: state.office.weather || "待登记",
    officials: state.office.officials || "待登记",
  };
  const doc = saved || live;
  function exportFile(csv) {
    let r = paperRows(doc).map((row) =>
      row.map((v) => String(v).replace(/^~/, "")),
    );
    const ws = XLSX.utils.aoa_to_sheet(r);
    if (csv)
      return download(
        doc.type + ".csv",
        "\uFEFF" + XLSX.utils.sheet_to_csv(ws),
        "text/csv",
      );
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, "成绩");
    XLSX.writeFile(wb, doc.type + ".xlsx");
  }
  return (
    <>
      <Tabs
        items={["编册与预览", "发布版本"]}
        value={tab}
        set={(i) => {
          T(i);
          H(null);
        }}
      />
      {tab === 1 ? (
        <Card title="发布档案">
          <Table
            headers={["文件", "版次", "发布时间", "查看"]}
            rows={files.map((x) => [
              x.type,
              x.version,
              x.when,
              <B onClick={() => H(x)}>查看原版</B>,
            ])}
          />
          {!files.length && <p>暂无已发布文件。</p>}
        </Card>
      ) : (
        <Card title="报表设置">
          <div className="toolbar">
            <label>
              表单{" "}
              <select value={type} onChange={(e) => Y(e.target.value)}>
                {[
                  "分轮成绩",
                  "总成绩",
                  "出场单",
                  "规则摘要",
                  "附页",
                  "整本成绩册",
                ].map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                checked={sig}
                onChange={(e) => Q(e.target.checked)}
              />
              纸质签字栏
            </label>
            <B
              onClick={() =>
                dialog(
                  "赛事报表资料",
                  <ReportFacts
                    value={eventFacts}
                    save={(facts) => {
                      change((s) => {
                        if (s.rules.event) {
                          s.rules.event.facts = facts;
                          if (s.draft && s.draft.eventId === s.eventId)
                            s.draft.facts = facts;
                        } else s.office.reportFacts = facts;
                      }, "更新赛事报表资料");
                      close();
                    }}
                  />,
                )
              }
            >
              编辑附页
            </B>
          </div>
        </Card>
      )}
      {(tab === 0 || saved) && (
        <>
          <div className="toolbar">
            <B onClick={() => window.print()}>
              <Printer />
              打印 / PDF
            </B>
            <B onClick={() => exportFile(false)}>Excel</B>
            <B onClick={() => exportFile(true)}>CSV</B>
            {!saved && (
              <B
                kind="primary"
                disabled={
                  ["分轮成绩", "总成绩", "整本成绩册"].includes(type) &&
                  !g.confirmed
                }
                onClick={() => {
                  const record = structuredClone({
                    ...live,
                    version:
                      "正式 v" +
                      (files.filter((x) => x.type === type).length + 1),
                    when: new Date().toLocaleString("zh-CN"),
                  });
                  change(
                    (s) =>
                      (s.office.reports = [
                        record,
                        ...(s.office.reports || []),
                      ]),
                    "发布 " + type + " " + record.version,
                  );
                  toast("已保存独立发布快照");
                }}
              >
                发布此版
              </B>
            )}
          </div>
          <div className="printArea">
            {doc.type === "整本成绩册" ? (
              <>
                <article className="paper">
                  <h2>{doc.title}</h2>
                  <h1>成绩册</h1>
                  <p>{doc.version}</p>
                  <h3>目录</h3>
                  <p>出场单　/　分轮成绩　/　总成绩　/　附页</p>
                </article>
                {["出场单", "分轮成绩", "总成绩", "附页"].map((t) => (
                  <Sheet key={t} doc={{ ...doc, type: t }} />
                ))}
              </>
            ) : (
              <Sheet doc={doc} />
            )}
          </div>
        </>
      )}
    </>
  );
}
