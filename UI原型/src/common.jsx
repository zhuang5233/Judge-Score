import React, { useId } from "react";
import {
  ArrowRight,
  CheckCircle,
  Clock,
  WarningCircle,
  PauseCircle,
} from "@phosphor-icons/react";
export const projects = ["个人自选", "混合团体", "双人同步"];
export const entrants = [
  ["林子安", "吉林", "17"],
  ["周明轩", "黑龙江", "03"],
  ["陆星河", "辽宁", "21"],
  ["陈远舟", "新疆", "09"],
  ["许泽宇", "吉林", "14"],
  ["何景川", "北京", "08"],
];
export const people = [
  entrants.map((x) => x[0]),
  ["吉林一队", "黑龙江一队", "辽宁一队", "新疆一队", "吉林二队", "北京一队"],
  [
    "林子安 / 许泽宇",
    "周明轩 / 陈远舟",
    "陆星河 / 何景川",
    "苏文 / 夏立",
    "李扬 / 徐鹏",
    "程朗 / 高越",
  ],
];
export const actionFields = ["腾空", "空中动作", "落地"],
  syncFields = ["起跳", "旋转", "着陆", "落区", "滑出"];
export const samples = [
  [1.8, 4.1, 1.4],
  [1.9, 4.3, 1.5],
  [1.9, 4.1, 1.3],
  [1.8, 4.1, 1.2],
  [1.8, 4.2, 1.2],
];
export const rowGame = (p) => ({
  index: 1,
  paused: false,
  confirmed: false,
  published: false,
  flags: [],
  revision: 1,
  status: "正常",
  code: p === 2 ? "bFdF" : "bFdFdF",
  dd: p === 2 ? "3.5250" : "5.1000",
  cards: (p === 2
    ? [
        [1.8, 4.2, 2],
        [1.2, 3, 1],
        [1, 1.5, 1, 1.5, 1.5],
        [1, 1, 1, 1.5, 1.5],
        [1, 1.5, 1, 1.5, 1.5],
      ]
    : samples
  ).map((x, i) => (i === 3 ? null : x)),
  history: [],
  members: [75.12, null, null],
  member: 1,
  seats: 5,
});
export function seatType(p, g, i) {
  if (p !== 2) return "动作";
  const n = g.seats - 3;
  return i < n ? (i < n / 2 ? "A 动作" : "B 动作") : "同步";
}
export function activeGroup(state, p) {
  const groups =
    state.rules.event?.groups.filter((group) => group.kind === p) || [];
  return (
    groups.find((group) => group.name === state.groupNames?.[p]) || groups[0]
  );
}
export const attemptStatuses = {
  DNS: "未出发",
  DNF: "未完成",
  DSQ: "取消资格",
  退赛: "退赛",
  成绩待定: "成绩待定",
};
export const isStatus = (value) => Object.hasOwn(attemptStatuses, value);
export const isScore = (value) =>
  value !== null &&
  value !== undefined &&
  value !== "" &&
  Number.isFinite(Number(value));
export function teamResult(members) {
  const scores = members.filter(isScore);
  if (!scores.length) return members.find(isStatus) ?? null;
  return (
    scores.reduce((sum, v) => sum + Math.round(Number(v) * 100), 0) / 100
  ).toFixed(2);
}
export function currentResult(game, project) {
  if (!game.confirmed) return null;
  const jump = isStatus(game.status) ? game.status : calc(game, project);
  if (project !== 1) return jump;
  if (game.member !== game.members.length - 1) return null;
  const values = game.members.slice();
  values[game.member] = jump;
  return teamResult(values);
}
export function parts(g, p) {
  return g.cards.map((_, i) =>
    seatType(p, g, i) === "同步" ? syncFields : actionFields,
  );
}
export function calc(g, p) {
  if (!g.code || !(Number(g.dd) > 0)) return null;
  if (g.status !== "正常" && g.status !== "重跳") return null;
  if (g.cards.some((x) => !x)) return null;
  const c = g.cards.map((row) => row.map((x) => Math.round(x * 10)));
  let q,
    den = 1;
  if (p === 2) {
    const sums = c.map((row) => row.reduce((a, b) => a + b, 0));
    if (c.length === 7) {
      if (!g.method) return null;
      const act = sums.slice(0, 4).sort((a, b) => a - b);
      const a =
        g.method === "四席求和除二"
          ? act.reduce((x, y) => x + y, 0) / 2
          : act[1] + act[2];
      q = (a + sums.slice(4).reduce((x, y) => x + y, 0)) * 6;
      den = 10;
    } else {
      q = sums.reduce((a, b) => a + b, 0) * 3;
      den = 5;
    }
    if (g.precision !== "保留全精度") {
      q = Math.trunc(q / den);
      den = 1;
    }
  } else {
    q = [0, 1, 2].reduce(
      (a, k) =>
        a +
        c
          .map((row) => row[k])
          .sort((x, y) => x - y)
          .slice(1, -1)
          .reduce((a, b) => a + b, 0),
      0,
    );
  }
  return (
    Math.trunc((q * Math.round(Number(g.dd) * 10000)) / (1000 * den)) / 100
  ).toFixed(2);
}
export function B({
  children,
  onClick,
  kind = "",
  disabled = false,
  type = "button",
  ...rest
}) {
  return (
    <button
      type={type}
      className={"btn " + kind}
      onClick={onClick}
      disabled={disabled}
      {...rest}
    >
      {children}
    </button>
  );
}
export function Tag({ children, tone = "green" }) {
  return <span className={"tag " + tone}>{children}</span>;
}
export function Card({ title, extra, children, sub, className = "" }) {
  return (
    <section className={("card " + className).trim()}>
      <header>
        <div>
          <h2>{title}</h2>
          {sub && <small>{sub}</small>}
        </div>
        {extra}
      </header>
      {children}
    </section>
  );
}
export function Field({ label, children, ...props }) {
  const id = useId();
  return (
    <label className="field" htmlFor={id}>
      {label}
      {children ? (
        React.cloneElement(children, { id })
      ) : (
        <input id={id} {...props} />
      )}
    </label>
  );
}
export function Table({ headers, rows }) {
  return (
    <div className="tableScroll">
      <table>
        <thead>
          <tr>
            {headers.map((h, i) => (
              <th key={i}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((v, j) => (
                <td key={j}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Tabs({ items, value, set }) {
  return (
    <div className="tabs">
      {items.map((x, i) => (
        <button
          key={x}
          className={value === i ? "selected" : ""}
          onClick={() => set(i)}
        >
          {x}
        </button>
      ))}
    </div>
  );
}
export function Form({ fields, submit, label = "保存", children }) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submit(Object.fromEntries(new FormData(e.currentTarget)));
      }}
    >
      <div className="formgrid">
        {fields.map(([key, title, val, options, required]) => (
          <Field key={key} label={title}>
            {options ? (
              <select
                name={key}
                defaultValue={val}
                required={required !== false}
              >
                {options.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            ) : (
              <input
                name={key}
                defaultValue={val}
                required={required !== false}
              />
            )}
          </Field>
        ))}
      </div>
      {children}
      <div className="actions">
        <B kind="primary" type="submit">
          {label}
          <ArrowRight />
        </B>
      </div>
    </form>
  );
}
export function download(name, content, type = "text/plain") {
  const u = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}
export function Stamp({ children }) {
  return (
    <span className="stamp">
      <span className="dot" />
      {children}
    </span>
  );
}
export function time() {
  return new Date().toLocaleTimeString("zh-CN", { hour12: false });
}
