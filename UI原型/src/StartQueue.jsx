import React, { useLayoutEffect, useRef, useState } from "react";
import { B, Card, entrants, people, Field } from "./common";
import { replayCommand } from "./Replay";

export function declaration(state, p, index, member, phase, jump) {
  const requested = (phase + "/第" + jump + "跳").replace(/\s/g, "");
  return (state.office["action" + p] || []).find(
    (row) =>
      row.name === people[p][index] &&
      (p !== 1 || row.member == null || row.member === member) &&
      (!row.jump || row.jump.replace(/\s/g, "") === requested),
  );
}
function JumpForm({ initial, rows, ddColumn, save }) {
  const [code, C] = useState(initial.code || ""),
    [dd, D] = useState(initial.dd || ""),
    [ramp, R] = useState(initial.ramp || "");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save({
          code: code.trim(),
          dd: Number(dd).toFixed(4),
          ramp: ramp.trim(),
        });
      }}
    >
      <div className="formgrid">
        <Field label="申报动作代码">
          <input
            autoFocus
            required
            list="queue-dd-codes"
            value={code}
            onChange={(e) => {
              const v = e.target.value;
              C(v);
              const entry = rows.find((r) => r.code === v);
              D(entry?.[ddColumn] || "");
            }}
          />
        </Field>
        <datalist id="queue-dd-codes">
          {rows.map((r, i) => (
            <option key={i} value={r.code} />
          ))}
        </datalist>
        <Field label="难度系数 DD">
          <input
            required
            type="number"
            min=".0001"
            step=".0001"
            value={dd}
            onChange={(e) => D(e.target.value)}
          />
        </Field>
        <Field label="台号">
          <input
            required
            value={ramp}
            onChange={(e) => R(e.target.value)}
            placeholder="例如 2"
          />
        </Field>
      </div>
      <B
        type="submit"
        kind="primary"
        disabled={!code.trim() || !ramp.trim() || !(Number(dd) > 0)}
      >
        保存本跳申报
      </B>
    </form>
  );
}
export function StartQueue({ ctx, order, group, phase, feed, event }) {
  const { p, g, state, change, dialog, close, toast } = ctx,
    jump = g.jump || 1,
    at = order.indexOf(g.index);
  const [expanded, E] = useState(null);
  const scrollBox = useRef(null);
  const currentRow = useRef(null);
  useLayoutEffect(() => {
    const box = scrollBox.current,
      row = currentRow.current;
    if (!box || !row) return;
    const bounds = box.getBoundingClientRect();
    const header = box.querySelector("thead").getBoundingClientRect().height;
    const rect = row.getBoundingClientRect();
    if (rect.top < bounds.top + header)
      box.scrollTop += rect.top - bounds.top - header;
    else if (rect.bottom > bounds.bottom)
      box.scrollTop += rect.bottom - bounds.bottom;
  }, [event, p, group, phase, jump, g.index, g.member, at]);
  const members = p === 1 ? [0, 1, 2] : [null];
  const clipsByRow = new Map();
  function rowFor(record) {
    try {
      const [project, gr, ph, n, index, member] = JSON.parse(record.attempt);
      return project === p && gr === group && ph === phase && n === jump
        ? JSON.stringify([index, member])
        : null;
    } catch {
      return null;
    }
  }
  for (const clip of feed.data?.clips || []) {
    const key = rowFor(clip);
    if (key) {
      if (!clipsByRow.has(key)) clipsByRow.set(key, []);
      clipsByRow.get(key).push(clip);
    }
  }
  const rec = feed.data?.recording;
  const recordingKey = rec && rowFor(rec);
  function edit(index, member, values) {
    const name = people[p][index],
      target = p === 1 ? name + " · 成员 " + (member + 1) : name;
    const rows = [...(state.office.dd || [])]
      .reverse()
      .concat([{ code: "bFdFdF", m: "5.1000", f: "5.4060" }]);
    const column =
      p === 1
        ? member === 0
          ? "f"
          : "m"
        : group.includes("女子")
          ? "f"
          : group.includes("男子")
            ? "m"
            : "";
    dialog(
      "修改出场动作 · " + entrants[index][2] + "号 " + target,
      <JumpForm
        initial={values}
        rows={rows}
        ddColumn={column}
        save={(v) => {
          change(
            (s) => {
              const leg = s.games[p],
                key = "action" + p;
              const entry = {
                ...v,
                name,
                member,
                jump: phase + " / 第 " + jump + " 跳",
                actual: v.code,
                why: "赛前变更",
              };
              s.office[key] = [entry, ...(s.office[key] || [])];
              if (leg.index === index && (p !== 1 || leg.member === member)) {
                Object.assign(leg, v);
                leg.revision++;
              }
            },
            "赛前动作变更 · " +
              target +
              " · " +
              v.code +
              " · DD " +
              v.dd +
              " · 台号 " +
              v.ramp,
          );
          close();
        }}
      />,
    );
  }
  return (
    <Card
      title="出场队列"
      className="deskQueue"
      extra={
        <span className="count">
          第 {jump} 跳 · {at + 1} / {order.length}{" "}
          {p === 1 ? "队" : p === 2 ? "对" : "人"}
        </span>
      }
    >
      <div className="startList" ref={scrollBox}>
        <table>
          <thead>
            <tr>
              {["序", "号码／选手", "动作／DD", "台号", "录像", "操作"].map(
                (h) => (
                  <th key={h}>{h}</th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {order.flatMap((index, seq) =>
              members.map((member) => {
                const key = JSON.stringify([index, member]),
                  isCurrent =
                    index === g.index && (p !== 1 || member === g.member);
                const previous =
                  seq < at || (seq === at && p === 1 && member < g.member);
                const old = g.history.findLast((h) => h.index === index);
                const decl = declaration(state, p, index, member, phase, jump);
                const departed =
                  g.departedActions?.[
                    JSON.stringify([phase, jump, index, member])
                  ];
                const values = isCurrent
                  ? { code: g.code, dd: g.dd, ramp: g.ramp || decl?.ramp }
                  : departed || decl || {};
                const eligible =
                  !state.archived &&
                  !previous &&
                  (!isCurrent ||
                    (!g.confirmed && !g.published && !g.cards.some(Boolean)));
                const clips = clipsByRow.get(key) || [];
                return (
                  <React.Fragment key={key}>
                    <tr
                      className={isCurrent ? "onStart" : ""}
                      ref={isCurrent ? currentRow : null}
                      aria-current={isCurrent ? "step" : undefined}
                    >
                      <td>
                        {seq + 1}
                        {isCurrent && <small>当前</small>}
                      </td>
                      <td>
                        <b>
                          <span className="startBib">{entrants[index][2]}</span>{" "}
                          {people[p][index]}
                        </b>
                        <small>
                          {p === 1 ? "成员 " + (member + 1) + " · " : ""}
                          {entrants[index][1]}
                          {previous
                            ? " · " + (old?.status || "已出场")
                            : isCurrent && g.status !== "正常"
                              ? " · " + g.status
                              : ""}
                        </small>
                      </td>
                      <td className="jumpValues">
                        {values.code || "未申报"}
                        <small>{values.dd || "—"}</small>
                      </td>
                      <td>{values.ramp || "—"}</td>
                      <td>
                        {recordingKey === key && <small>{rec.status}</small>}
                        {clips.length ? (
                          <button
                            className="textbtn"
                            aria-expanded={expanded === key}
                            onClick={() => E(expanded === key ? null : key)}
                          >
                            {clips.length} 段
                          </button>
                        ) : feed.online ? (
                          "—"
                        ) : (
                          "未连接"
                        )}
                      </td>
                      <td>
                        {eligible ? (
                          <button
                            className="textbtn"
                            onClick={() => edit(index, member, values)}
                          >
                            修改
                          </button>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                    {expanded === key && clips.length > 0 && (
                      <tr>
                        <td colSpan="6">
                          <div className="queueClips">
                            {clips.map((c) => (
                              <button
                                key={c.id}
                                disabled={!feed.online || !feed.master}
                                onClick={() =>
                                  replayCommand(event, "replay", {
                                    id: c.id,
                                  }).catch((e) => toast(e.message))
                                }
                              >
                                ▶　
                                {new Date(c.created).toLocaleTimeString(
                                  "zh-CN",
                                )}
                                　{c.duration.toFixed(1)} 秒　{c.label}
                              </button>
                            ))}
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              }),
            )}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
