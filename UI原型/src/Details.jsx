import React, { useState } from "react";
import {
  Card,
  Field,
  Table,
  B,
  Form,
  Tag,
  projects,
  entrants,
  people,
  calc,
  isStatus,
  time,
} from "./common";
export function Protocol({ ctx }) {
  const { g, p, state, change, dialog, close, toast } = ctx;
  const [view, V] = useState(0);
  let rows = state.office.incidents || [],
    key = "facts" + p,
    game = g;
  const menus = [
    "赛程与场地",
    "资格与限额",
    "动作及录像",
    "临场决定",
    "恢复核对",
  ];
  const fields = [
    [
      ["day", "比赛日", "2026-11-21"],
      ["start", "起始时间", "09:00"],
      ["site", "场地与跳台", "主赛道 / 三周台"],
      ["weather", "现场天气与测量时间", ""],
      ["chief", "裁判与技术代表", ""],
    ],
    [
      ["units", "报队及跨单位限额", ""],
      ["age", "年龄组、资格来源与边界", ""],
      ["reg", "替补递补及名单锁定时点", ""],
      ["source", "规程、条款和有效期", ""],
    ],
    [
      ["declared", "申报动作", g.code],
      ["actualA", "A／个人实际动作", g.code],
      ...(p === 2 ? [["actualB", "B 实际动作", g.code]] : []),
      ["dd", "实际 DD（四位小数）", g.dd],
      ["clip", "授权录像来源或片段号", "", null, false],
      ["why", "临场变更原因（选填）", "", null, false],
    ],
    [
      [
        "status",
        "本场处置",
        "缩短赛程",
        ["缩短赛程", "取消比赛", "末位同分", "替补递补", "重跳计入"],
      ],
      ["affects", "涉及组别、轮次与参赛单位", ""],
      ["result", "采用成绩与后续编排办法", ""],
      ["basis", "线下结论或规程依据（选填）", "", null, false],
    ],
    [
      ["stage", "主机任期与恢复点", ""],
      ["receipt", "最后确认跳次／各席最后回执", ""],
      ["published", "最后公布版本", ""],
      ["missing", "未收、待核查及补录清单", ""],
      ["next", "下一出场与复赛时间", ""],
    ],
  ];
  return (
    <>
      <div className="tabs">
        {menus.map((v, i) => (
          <button
            key={v}
            className={i === view ? "selected" : ""}
            onClick={() => V(i)}
          >
            {v}
          </button>
        ))}
      </div>
      <Form
        key={view}
        fields={fields[view].map(([k, l, d, o, r]) => [
          k,
          l,
          state.office[key]?.[view]?.[k] ?? d,
          o,
          r,
        ])}
        label="记录并保存"
        submit={(v) => {
          if (
            view === 2 &&
            (!/^\d+(\.\d{1,4})?$/.test(v.dd) || Number(v.dd) <= 0)
          )
            return toast("请填写有效 DD，最多四位小数");
          change((s) => {
            s.office[key] ??= {};
            s.office[key][view] = v;
            s.office.incidents = [
              {
                when: time(),
                item: menus[view],
                result: Object.values(v).join(" / "),
              },
              ...rows,
            ];
            if (view === 2) {
              const a = s.games[p];
              a.code = v.actualA;
              a.dd = v.dd;
              a.revision++;
              a.published = false;
              if (p === 2 && v.actualA !== v.actualB) {
                a.status = "DNF";
                a.confirmed = true;
              }
            }
          }, "登记" + menus[view]);
          close();
          toast("已保存记录");
        }}
      />
    </>
  );
}
export function Launcher({ ctx }) {
  const { state, change, toast } = ctx;
  const v = state.office.host || {
    running: true,
    os: "Apple 芯片 Mac",
    addr: "ae.local",
    backup: "独立备份盘",
  };
  return (
    <>
      <Tag tone="stone">启动器界面演示</Tag>
      <Form
        fields={[
          [
            "os",
            "主机平台",
            v.os,
            ["Apple 芯片 Mac", "Intel Mac", "Windows 11 x64"],
          ],
          ["addr", "局域网主机名", v.addr],
          ["backup", "独立备份位置", v.backup],
        ]}
        label="保存启动配置"
        submit={(values) => {
          change((s) => (s.office.host = { ...v, ...values }), "保存主机配置");
          toast("启动配置已保存");
        }}
      />
      <Table
        headers={["检查", "当前读数"]}
        rows={[
          ["服务地址", "https://" + v.addr],
          ["应用、数据库、报表服务", v.running ? "模拟运行" : "模拟停止"],
          ["证书、时间、剩余磁盘", "赛前逐项实测"],
          ["独立副本", v.backup],
        ]}
      />
      <div className="actions">
        <B
          onClick={() => {
            change(
              (s) => (s.office.host = { ...v, running: !v.running }),
              "模拟服务启停",
            );
            toast(v.running ? "已模拟停止" : "已模拟启动");
          }}
        >
          {v.running ? "模拟停止服务" : "模拟启动服务"}
        </B>
      </div>
    </>
  );
}
export function History({ ctx }) {
  const { state, p, g, change, toast } = ctx,
    [idx, I] = useState(0),
    [edited, E] = useState(false);
  const pub = state.versions.filter((x) => x.p === p),
    x = pub[idx];
  if (!x)
    return <p>本项目暂无已公布跳次。公布后可按发布版本查询并发起更正。</p>;
  return (
    <>
      <Field label="原成绩版本">
        <select
          value={idx}
          onChange={(e) => {
            I(+e.target.value);
            E(false);
          }}
        >
          {pub.map((r, i) => (
            <option key={r.id} value={i}>
              {r.name} · {r.when} · v{r.rev}
            </option>
          ))}
        </select>
      </Field>
      <Table
        headers={["参赛单位", "原跳分", "动作", "DD", "原版"]}
        rows={[[x.name, x.score, x.code, x.dd, "v" + x.rev]]}
      />
      <p>
        更正前核对下一轮是否开赛、已发布名单和成绩册。系统保留原件并生成新版本。
      </p>
      <B disabled={isStatus(x.score)} onClick={() => E(!edited)}>
        编辑修订分卡
      </B>
      {edited && (
        <Form
          fields={[
            ["seat", "需改席位", "J1", x.cards.map((_, i) => "J" + (i + 1))],
            ["values", "各分项新值（以空格分隔）", ""],
            ["reason", "原因及影响范围（选填）", "", null, false],
          ]}
          label="复算并记录更正版本"
          submit={(v) => {
            const i = Number(v.seat.slice(1)) - 1,
              arr = v.values.trim().split(/\s+/).map(Number),
              old = x.cards[i];
            const max = old?.length === 5 ? [2, 2, 2, 2, 2] : [2, 5, 3];
            if (
              !old ||
              arr.length !== old.length ||
              arr.some(
                (n, j) =>
                  !Number.isFinite(n) ||
                  n < 0 ||
                  n > max[j] ||
                  !Number.isInteger(
                    Math.round(n * 100) / (max.length === 5 ? 50 : 10),
                  ),
              )
            )
              return toast("分项数量、范围或精度无效");
            let cards = structuredClone(x.cards);
            cards[i] = arr;
            let tmp = { ...g, ...x, status: "正常", cards };
            const score = calc(tmp, p);
            if (!score) return toast("此分卡需要核定的计算口径");
            const latest = pub.find((r) => r.name === x.name);
            if (latest.id !== x.id) return toast("请选用此跳最新版本");
            change(
              (s) => {
                s.versions.unshift({
                  ...x,
                  id: Date.now(),
                  when: time(),
                  rev: x.rev + 1,
                  cards,
                  score,
                });
                if (x.name === people[p][g.index] && g.published) {
                  Object.assign(s.games[p], { cards, revision: x.rev + 1 });
                }
                s.games[p].history.forEach((h) => {
                  if (h.name === x.name) h.score = score;
                });
              },
              "更正已公布跳次 " +
                v.seat +
                " " +
                old.join("/") +
                " → " +
                arr.join("/") +
                " · " +
                v.reason,
            );
            I(0);
            E(false);
            toast("已记录修订；原版可查");
          }}
        />
      )}
    </>
  );
}
