import {athleteRows} from "./Athletes";
import React from "react";
import { CheckCircle, Clock, FlagBanner } from "@phosphor-icons/react";
import {
  entrants,
  people,
  actionFields,
  syncFields,
  seatType,
  isStatus,
  B,
  Table,
} from "./common";
import { roundFacts } from "./EventFacts";
const dash = "—";
const jumpTitle = (code) =>
  ({
    bFdFdF: "向后翻腾 · 转体一周、两周、两周",
    bFdF: "向后翻腾 · 转体一周、两周",
  })[code] || "";
export function Chief({
  ctx,
  phase,
  group,
  name,
  bib,
  ready,
  score,
  status,
  confirm,
  flag,
}) {
  const { state, g, p } = ctx,
    facts = state.rules.event?.facts || state.office.reportFacts || {},
    order = state.office["list" + p] || entrants.map((_, i) => i),
    sequence = order.indexOf(g.index),
    next =
      p === 1 && g.member < 2
        ? name + " · 成员 " + (g.member + 2)
        : people[p][order[sequence + 1]];
  const fields = p === 2 ? [...actionFields, ...syncFields] : actionFields;
  const cssKind = (v, j, vals) => {
    if (p === 2 || vals.some((x) => x == null)) return "";
    const idxs = vals.map((x, i) => [x, i]).sort((a, b) => a[0] - b[0]);
    return j === idxs[0][1] ? "low" : j === idxs.at(-1)[1] ? "high" : "";
  };
  return (
    <section className="chiefScreen">
      <header className="chiefStrip">
        <div>
          <small>
            {group}　/　{phase}
          </small>
          <h2>
            出场 {sequence + 1}　号码 {bib}　{name}
          </h2>
          <b>{g.code}</b>{" "}
          <span>
            {jumpTitle(g.code)}　 DD {g.dd}
          </span>
        </div>
        <div>
          <small>下一出场</small>
          <strong>{next || "本轮结束"}</strong>
        </div>
      </header>
      <div className="chiefBody">
        <div className="tableScroll">
          <table>
            <thead>
              <tr>
                <th>分项／席位</th>
                {g.cards.map((_, j) => (
                  <th key={j}>
                    J{j + 1}
                    <small>
                      {facts.judges?.find(
                        (r) => r[0]?.toUpperCase() === "J" + (j + 1),
                      )?.[1] || ""}{" "}
                      {p === 2 ? seatType(p, g, j) : ""}
                    </small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {fields.map((f) => {
                const vals = g.cards.map(
                  (r, j) =>
                    r?.[
                      (seatType(p, g, j) === "同步"
                        ? syncFields
                        : actionFields
                      ).indexOf(f)
                    ],
                );
                return (
                  <tr key={f}>
                    <th>{f}</th>
                    {vals.map((v, j) => {
                      const cl = cssKind(v, j, vals);
                      return (
                        <td key={j}>
                          <span
                            className={cl}
                            title={
                              cl === "high"
                                ? "舍弃最高值"
                                : cl === "low"
                                  ? "舍弃最低值"
                                  : undefined
                            }
                          >
                            {v == null ? dash : v.toFixed(1)}
                          </span>
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
              <tr className="totals">
                <th>席位合计</th>
                {g.cards.map((r, j) => (
                  <td key={j}>
                    {r ? r.reduce((a, b) => a + b, 0).toFixed(1) : dash}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
          {p !== 2 && (
            <p className="matrixLegend">
              <i />
              舍弃最高值 <i />
              舍弃最低值
            </p>
          )}
        </div>
        <section className="chiefStatus">
          {g.confirmed ? <CheckCircle size={52} /> : <Clock size={48} />}
          <strong>{status}</strong>
          <span>
            {ready} / {g.seats} 席已收
          </span>
          <small>本跳成绩</small>
          <b>{isStatus(g.status) ? g.status : score || dash}</b>
          <B
            kind="primary"
            disabled={
              ready !== g.cards.length ||
              !score ||
              g.confirmed ||
              g.paused ||
              g.flags.length > 0
            }
            onClick={confirm}
          >
            {g.confirmed ? "本跳已确认" : "确认本跳"}
          </B>
          <B disabled={g.confirmed || isStatus(g.status)} onClick={flag}>
            标记待核查
          </B>
        </section>
      </div>
    </section>
  );
}
function effective(cards) {
  if (!cards || cards.length !== 5 || cards.some((x) => !x || x.length !== 3))
    return null;
  return [0, 1, 2].map((i) =>
    cards
      .map((x) => x[i])
      .sort((a, b) => a - b)
      .slice(1, 4)
      .reduce((a, b) => a + b, 0),
  );
}
export function Broadcast({ ctx, group, phase, name, bib }) {
  const { state, g, p } = ctx,
    facts = state.rules.event?.facts || state.office.reportFacts || {},
    weather = roundFacts(facts, group, phase).weather;
  const pub = state.versions.filter(
    (x) => x.p === p && x.phase === phase && (!x.group || x.group === group),
  );
  const byName = new Map();
  for (const v of pub) {
    if (!byName.has(v.name)) byName.set(v.name, v);
  }
  const value = (x) => (p === 1 ? x.teamScore : x.score),
    ranked = [...byName.values()]
      .filter((x) => value(x) != null && Number.isFinite(Number(value(x))))
      .sort((a, b) => Number(value(b)) - Number(value(a)));
  const listed = [
    ...ranked,
    ...[...byName.values()].filter(
      (x) => isStatus(value(x)) || (value(x) == null && isStatus(x.score)),
    ),
  ];
  const rank = (x) =>
    ranked.findIndex((v) => Number(value(v)) === Number(value(x))) + 1;
  const cur = byName.get(name),
    eff = cur && !isStatus(cur.score) && p !== 2 ? effective(cur.cards) : null,
    display = cur?.score ?? dash,
    profile = athleteRows(state,p).rows.find((v) => v.name === name);
  const birth = Number(profile?.birthYear),
    year = Number((state.rules.event?.date || "").slice(0, 4));
  const age = year > 0 && birth > 0 && year >= birth ? year - birth : null;
  const approvedPhoto =
    typeof profile?.photo === "string" &&
    /^data:image\/(jpeg|png);base64,/.test(profile.photo);
  const list = state.office["list" + p] || entrants.map((_, i) => i),
    at = list.indexOf(g.index),
    up = list.slice(at + 1),
    actions = state.office["action" + p] || [];
  return (
    <section className="caster">
      <header>
        <strong>
          <FlagBanner /> {group}　{phase}
        </strong>
        <span>
          第 {at + 1} / {list.length} 位出场
        </span>
        <b>公开播报</b>
      </header>
      <div className="casterGrid">
        <section>
          <div className="spotStats">
            <div>
              即时名次
              <strong>{cur && ranked.includes(cur) ? rank(cur) : dash}</strong>
            </div>
            <div>
              场地风况<strong>{weather?.[6] || dash}</strong>
              <small>{weather?.[7] ? weather[7] + " km/h" : "暂无风速"}</small>
            </div>
            <div>
              资格名次<strong>{profile?.qualification || dash}</strong>
              {age !== null && <small>年龄 {age} 岁</small>}
            </div>
            {approvedPhoto && (
              <img className="casterPhoto" alt={name} src={profile.photo} />
            )}
          </div>
          <div className="casterName">
            <span>号码 {bib}</span>
            <b>{name}</b>
            <strong>{entrants[g.index][1]}</strong>
          </div>
          <div className="scoreRibbon">
            <span>{cur ? "已公布" : "等待公布"}</span>
            <span>
              本跳成绩 <b>{display}</b>
            </span>
          </div>
          <div className="breakdown">
            <dl>
              {(p === 2
                ? ["同步席 1", "同步席 2", "同步席 3"]
                : actionFields
              ).map((f, i) => (
                <React.Fragment key={f}>
                  <dt>{f}</dt>
                  <dd>
                    {eff
                      ? eff[i].toFixed(1)
                      : p === 2 &&
                          !isStatus(cur?.score) &&
                          cur?.cards?.slice(-3)[i]
                        ? cur.cards
                            .slice(-3)
                            [i].reduce((a, b) => a + b, 0)
                            .toFixed(1)
                        : dash}
                  </dd>
                </React.Fragment>
              ))}
            </dl>
            <div>
              <small>动作／难度系数</small>
              <h3>
                {cur?.code || g.code}　{cur?.dd || g.dd}
              </h3>
              {jumpTitle(cur?.code || g.code)}
            </div>
          </div>
          <h3 className="casterLabel">随后出场</h3>
          <Table
            headers={[
              "顺序",
              "号码",
              "参赛单位",
              "代表单位",
              "动作",
              "跳台",
              "DD",
            ]}
            rows={up.map((i, j) => {
              const d = actions.find((v) => v.name === people[p][i]);
              return [
                at + j + 2,
                entrants[i][2],
                people[p][i],
                entrants[i][1],
                d?.code || dash,
                d?.ramp || dash,
                d?.dd || dash,
              ];
            })}
          />
        </section>
        <section className="publicRank">
          <h3 className="casterLabel">已公布排名</h3>
          <div className="tableScroll">
            <table>
              <thead>
                <tr>
                  {[
                    "名次",
                    "号码",
                    "姓名／队名",
                    "单位",
                    ...(p === 2 ? [] : ["腾空", "空中", "落地"]),
                    "动作",
                    "DD",
                    p === 1 ? "队分" : "成绩",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {listed.map((x) => (
                  <tr key={x.name} className={x.name === name ? "mark" : ""}>
                    <td>{ranked.includes(x) ? rank(x) : dash}</td>
                    <td>{x.bib}</td>
                    <td>{x.name}</td>
                    <td>{entrants[people[p].indexOf(x.name)]?.[1] || dash}</td>
                    {p !== 2 &&
                      [0, 1, 2].map((i) => (
                        <td key={i}>
                          {isStatus(x.score)
                            ? dash
                            : effective(x.cards)?.[i].toFixed(1) || dash}
                        </td>
                      ))}
                    <td>{x.code}</td>
                    <td>{x.dd}</td>
                    <td>
                      {value(x) ??
                        (isStatus(x.score) ? "成员 " + x.score : dash)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!listed.length && <p>等待本阶段首个已公布成绩</p>}
        </section>
      </div>
    </section>
  );
}
