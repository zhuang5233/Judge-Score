import { StartQueue, declaration } from "./StartQueue";
import { ReplayPanel, useReplay } from "./Replay";
import { eventKey } from "./EventLibrary";
import { Chief, Broadcast } from "./OfficialsScreens";
import React, { useState } from "react";
import { Advancement } from "./Results";
import { Protocol, History } from "./Details";
import {
  Pause,
  Play,
  ArrowRight,
  CheckCircle,
  UsersThree,
  Timer,
  ClipboardText,
  PencilSimple,
  Clock,
  FlagBanner,
  ArrowUpRight,
  WarningCircle,
} from "@phosphor-icons/react";
import {
  projects,
  entrants,
  people,
  currentResult,
  teamResult,
  isStatus,
  attemptStatuses,
  parts,
  seatType,
  calc,
  actionFields,
  syncFields,
  samples,
  B,
  Card,
  Table,
  Tag,
  Stamp,
  Field,
  Form,
  Tabs,
  time,
} from "./common";
const exampleScores = ["121.89", "118.40", "114.72"];
function ordinal(i) {
  return String(i + 1).padStart(2, "0");
}
function editCard(ctx, i, mode) {
  const { g, p, update, dialog, close, toast } = ctx;
  if (isStatus(g.status)) return toast("请先在本跳控制中恢复收分");
  dialog(
    mode + " · J" + (i + 1),
    <CardForm
      {...ctx}
      i={i}
      mode={mode}
      done={(v, why) => {
        update(
          (a) => {
            a.cards[i] = v;
            a.flags = a.flags.filter((n) => n !== i);
            a.revision++;
            if (mode === "更正分卡") a.published = false;
          },
          mode +
            " J" +
            (i + 1) +
            " " +
            (g.cards[i]?.join("/") || "空") +
            " → " +
            v.join("/") +
            (why ? " · " + why : ""),
        );
        close();
        toast("分卡已记录 · 模拟回执");
      }}
    />,
  );
}
function CardForm({ g, p, i, mode, done }) {
  const labels = parts(g, p)[i],
    sync = labels === syncFields;
  const [vals, V] = useState(g.cards[i]?.map(String) || labels.map(() => "")),
    [why, W] = useState(""),
    [preview, P] = useState(false);
  const max = sync ? [2, 2, 2, 2, 2] : [2, 5, 3];
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (mode === "更正分卡" && !preview) {
          P(true);
          return;
        }
        done(vals.map(Number), why);
      }}
    >
      <p>
        当前跳 · {people[p][g.index]} · {seatType(p, g, i)}席
      </p>
      <div className="formgrid">
        {labels.map((x, j) => (
          <Field key={x} label={x + "（0–" + max[j] + "）"}>
            <input
              autoFocus={j === 0}
              type="number"
              step={sync ? 0.5 : 0.1}
              min="0"
              max={max[j]}
              value={vals[j]}
              required
              onChange={(e) => {
                V(vals.map((v, k) => (k === j ? e.target.value : v)));
                P(false);
              }}
            />
          </Field>
        ))}
      </div>
      {mode !== "提交分卡" && (
        <Field label="操作备注（选填）">
          <input value={why} onChange={(e) => W(e.target.value)} />
        </Field>
      )}
      {preview && (
        <p className="notice">
          原分 {g.cards[i].join(" / ")} → 新分 {vals.join(" / ")}
          。本跳、项目排名、晋级名单及已发布成绩须重新核对。
        </p>
      )}
      <div className="actions">
        <B kind="primary" type="submit">
          {mode === "更正分卡" && !preview ? "预览更正影响" : mode}
        </B>
      </div>
    </form>
  );
}
function Matrix({ g, p, admin, ctx }) {
  const sync = p === 2;
  const fields = sync ? [...actionFields, ...syncFields] : actionFields;
  return (
    <Table
      headers={["评分项", ...g.cards.map((_, i) => "J" + (i + 1))]}
      rows={[
        ...fields.map((f, k) => {
          const a = g.cards.map((v, i) => v?.[parts(g, p)[i].indexOf(f)]);
          const sorted = a.map((v, i) => [v, i]).sort((l, r) => l[0] - r[0]);
          return [
            f,
            ...a.map((v, i) =>
              v == null ? (
                "—"
              ) : !sync &&
                !a.includes(undefined) &&
                [sorted[0][1], sorted.at(-1)[1]].includes(i) ? (
                <del title="本项舍弃">{v.toFixed(1)}</del>
              ) : (
                v.toFixed(1)
              ),
            ),
          ];
        }),
        [
          "席位合计",
          ...g.cards.map((v) =>
            v ? v.reduce((a, b) => a + b, 0).toFixed(1) : "—",
          ),
        ],
        ...(admin
          ? [
              [
                "分卡操作",
                ...g.cards.map((v, i) => (
                  <button
                    className="textbtn"
                    onClick={() =>
                      editCard(ctx, i, v ? "更正分卡" : "纸单补录")
                    }
                  >
                    {v ? "更正" : "补录"}
                  </button>
                )),
              ],
            ]
          : []),
      ]}
    />
  );
}
function Bib({ n }) {
  return (
    <div className="bib">
      <span>号码布</span>
      <b>{n}</b>
    </div>
  );
}
export function Live(ctx) {
  const { state, p, g, role, page, go, change, update, dialog, close, toast } =
    ctx;
  const [seat, Seat] = useState(3),
    [tab, T] = useState(0),
    [offline, O] = useState(false),
    [draft, V] = useState(() => {
      try {
        return JSON.parse(sessionStorage.getItem("aerial-card-drafts") || "{}");
      } catch {
        return {};
      }
    }),
    [focused, Focus] = useState(0),
    [countdown, CD] = useState(null);
  React.useEffect(() => {
    if (countdown == null || countdown === 0) return;
    const id = setTimeout(() => CD(countdown - 1), 1000);
    return () => clearTimeout(id);
  }, [countdown]);
  React.useEffect(() => {
    try {
      sessionStorage.setItem("aerial-card-drafts", JSON.stringify(draft));
    } catch {
      /* Draft stays in this session. */
    }
  }, [draft]);
  const name = people[p][g.index],
    bib = entrants[g.index][2],
    ready = g.cards.filter(Boolean).length,
    done = ready === g.cards.length,
    score = calc(g, p),
    group = ctx.active?.name || ["男子个人", "混合团体", "男子双人"][p],
    phase = state.rules.active?.[p]?.[0]?.name || "资格赛",
    ns = g.seats;
  const marked = isStatus(g.status);
  const status = marked
    ? g.status
    : g.paused
      ? "已暂停"
      : g.published
        ? "已公布"
        : g.confirmed
          ? "已确认"
          : g.flags.length
            ? "待核查"
            : done
              ? "待核分"
              : "正在收分";
  const feed = useReplay(page === "控制台" ? eventKey(state) : null);
  const order = state.office["list" + p] || entrants.map((_, i) => i);
  const seq = order.indexOf(g.index),
    nextIndex = order[seq + 1];
  const restartCount = (g.restarts || []).filter(
    (r) => r.index === g.index && (p !== 1 || r.member === g.member),
  ).length;
  const meta = {
    event: eventKey(state),
    title: state.title,
    target: bib + " 号" + (p === 1 ? " · 成员 " + (g.member + 1) : ""),
    attempt: JSON.stringify([
      p,
      group,
      phase,
      g.jump || 1,
      g.index,
      p === 1 ? g.member : null,
      restartCount,
    ]),
    label: [
      group,
      phase,
      "第" + (g.jump || 1) + "跳",
      bib + "号 " + name,
      p === 1 ? "成员 " + (g.member + 1) : "",
      restartCount ? "重跳 " + restartCount : "",
    ]
      .filter(Boolean)
      .join(" · "),
  };
  function flag() {
    dialog(
      "标记分卡待核查",
      <Form
        fields={[
          ["seat", "目标席位", "J1", g.cards.map((_, i) => "J" + (i + 1))],
          ["why", "疑问分项及原因", ""],
        ]}
        submit={(v) => {
          update(
            (a) => {
              a.flags = [...new Set([...a.flags, Number(v.seat.slice(1)) - 1])];
            },
            "核查 " + v.seat + " · " + v.why,
          );
          close();
        }}
        label="交管理员核查"
      />,
    );
  }
  function publish() {
    change((s) => {
      s.games[p].published = true;
      s.versions.unshift({
        id: Date.now(),
        p,
        name,
        method: g.method,
        precision: g.precision,
        seats: g.seats,
        status: g.status,
        member: p === 1 ? g.member : null,
        score: score ?? g.status,
        when: time(),
        rev: g.revision,
        bib,
        code: g.code,
        dd: g.dd,
        cards: structuredClone(g.cards),
        phase,
        group,
        teamScore: p === 1 ? currentResult(g, p) : null,
      });
    }, "公布本跳成绩 " + name);
    toast("成绩已进入公开播报视图");
  }
  const historical = [...g.history].reverse();
  if (page === "排名与晋级")
    return <Advancement {...ctx} phase={phase} group={group} name={name} />;
  if (page === "播报视图")
    return (
      <Broadcast ctx={ctx} group={group} phase={phase} name={name} bib={bib} />
    );
  const identity = (
    <div className="identity">
      <div className="heroHead">
        <span>
          <span className="liveDot" />
          当前出场
        </span>
        <span>
          {group}　/　{phase}　/　第 1 跳
        </span>
      </div>
      <div className="athlete">
        <Bib n={bib} />
        <div>
          <h2>{name}</h2>
          <span>
            {entrants[g.index][1]}代表队　 ·　
            {p === 1
              ? ["女子 · 苏文", "男子 A · 周明轩", "男子 B · 陈远舟"][
                  g.member
                ] +
                " · " +
                (g.member + 1) +
                "/3"
              : p === 2
                ? "A 左台 / B 右台"
                : ctx.active?.name || "男子成年组"}
          </span>
        </div>
      </div>
      <div className="heroFoot">
        <div>
          <small>动作代码</small>
          <b>{g.code}</b>
        </div>
        <div>
          <small>难度系数 DD</small>
          <b>{g.dd}</b>
        </div>
        <div>
          <small>出场顺序</small>
          <b>
            {ordinal(seq)} <em>/ {order.length}</em>
          </b>
        </div>
      </div>
    </div>
  );
  if (page === "裁判打分") {
    const keys = parts(g, p)[seat] || actionFields,
      isSync = keys === syncFields,
      max = isSync ? [2, 2, 2, 2, 2] : [2, 5, 3],
      id = [
        state.title,
        group,
        p,
        g.index,
        g.history.length,
        g.restarts?.length || 0,
        g.member,
        g.seats,
        seat,
      ].join("-"),
      vals = g.cards[seat] || draft[id] || keys.map(() => ""),
      locked = Boolean(g.cards[seat]) || marked;
    return (
      <>
        <div className="toolbar">
          <label>
            演示席位{" "}
            <select value={seat} onChange={(e) => Seat(+e.target.value)}>
              {g.cards.map((_, i) => (
                <option key={i} value={i}>
                  J{i + 1} · {seatType(p, g, i)}
                </option>
              ))}
            </select>
          </label>
          <B onClick={() => O(!offline)}>{offline ? "恢复连接" : "模拟断线"}</B>
        </div>
        <div className="two equal">
          {identity}
          <Card
            title={"J" + (seat + 1) + " · " + seatType(p, g, seat) + "评分"}
            extra={
              <Tag tone={offline ? "amber" : "green"}>
                {offline
                  ? "失联"
                  : marked
                    ? g.status
                    : locked
                      ? "已收 · 只读"
                      : "待提交"}
              </Tag>
            }
          >
            <form
              key={id}
              onSubmit={(e) => {
                e.preventDefault();
                if (locked || offline || g.paused || g.confirmed) return;
                update(
                  (a) => {
                    a.cards[seat] = vals.map(Number);
                    a.revision++;
                  },
                  "J" + (seat + 1) + " 首次提交",
                );
                toast("已收 · 模拟回执 " + id);
              }}
            >
              {keys.map((x, i) => (
                <label className="scoreInput" key={x}>
                  <span>
                    {x}
                    <small>0–{max[i]} 分</small>
                  </span>
                  <input
                    aria-label={x}
                    required
                    type="number"
                    min="0"
                    max={max[i]}
                    step={isSync ? 0.5 : 0.1}
                    value={vals[i]}
                    onFocus={() => Focus(i)}
                    disabled={locked || g.paused}
                    onChange={(e) =>
                      V({
                        ...draft,
                        [id]: vals.map((v, j) =>
                          i === j ? e.target.value : v,
                        ),
                      })
                    }
                  />
                </label>
              ))}
              {!locked && (
                <div className="keypad" aria-label="触屏数字键盘">
                  {[
                    "1",
                    "2",
                    "3",
                    "4",
                    "5",
                    "6",
                    "7",
                    "8",
                    "9",
                    ".",
                    "0",
                    "退格",
                  ].map((n) => (
                    <button
                      type="button"
                      key={n}
                      aria-label={"输入" + n}
                      disabled={g.paused}
                      onClick={() => {
                        let at = Math.min(focused, keys.length - 1),
                          s = String(vals[at] ?? "");
                        let val = n === "退格" ? s.slice(0, -1) : s + n;
                        if (/^\d?(\.\d?)?$/.test(val))
                          V({
                            ...draft,
                            [id]: vals.map((v, k) => (k === at ? val : v)),
                          });
                      }}
                    >
                      {n}
                    </button>
                  ))}
                </div>
              )}
              <B
                kind="primary wide"
                type="submit"
                disabled={locked || offline || g.paused || g.confirmed}
              >
                {marked
                  ? g.status
                  : locked
                    ? "已收取分卡"
                    : offline
                      ? "待发送 · 主机未收"
                      : "提交本跳分卡"}
              </B>
            </form>
          </Card>
        </div>
      </>
    );
  }
  if (page === "裁判长核分")
    return (
      <Chief
        ctx={ctx}
        group={group}
        phase={phase}
        name={name}
        bib={bib}
        score={score}
        status={status}
        ready={ready}
        flag={flag}
        confirm={() =>
          update((a) => (a.confirmed = true), "裁判长确认本跳 " + score)
        }
      />
    );
  function next() {
    if (nextIndex == null && (p !== 1 || g.member === 2)) {
      toast("本轮最后一个出场已完成");
      return;
    }
    if (marked && !g.published) publish();
    update((a) => {
      a.departedActions ??= {};
      a.departedActions[
        JSON.stringify([phase, a.jump || 1, a.index, p === 1 ? a.member : null])
      ] = { code: a.code, dd: a.dd, ramp: a.ramp };
      if (p === 1) {
        a.members[a.member] = score ?? g.status;
        if (a.member < 2) {
          a.member++;
        } else {
          a.history.push({
            name,
            score: teamResult(a.members),
            members: [...a.members],
            index: a.index,
          });
          a.index = nextIndex;
          a.member = 0;
          a.members = [null, null, null];
        }
      } else {
        a.history.push({
          name,
          score: score ?? g.status,
          status: marked ? g.status : null,
          index: a.index,
        });
        a.index = nextIndex;
      }
      const entry = declaration(
        state,
        p,
        a.index,
        p === 1 ? a.member : null,
        phase,
        a.jump || 1,
      );
      a.code = entry?.actual || entry?.code || "";
      a.dd = entry?.dd || "";
      a.ramp = entry?.ramp || "";
      a.cards = a.cards.map(() => null);
      a.flags = [];
      a.confirmed = false;
      a.published = false;
      a.status = "正常";
      delete a.statusReason;
      a.revision = 1;
    }, "激活下一出场");
  }
  function mark(action) {
    const description = attemptStatuses[action];
    const label =
      description && description !== action
        ? action + " · " + description
        : action;
    dialog(
      label,
      <Form
        fields={[["why", "备注（选填）", "", null, false]]}
        label={
          action === "正常"
            ? "确认恢复收分"
            : action === "重跳"
              ? "确认重跳"
              : "确认标记"
        }
        submit={({ why }) => {
          update(
            (a) => {
              if (action === "重跳") {
                a.restarts ??= [];
                a.restarts.push({
                  name,
                  index: a.index,
                  member: a.member,
                  revision: a.revision,
                  status: a.status,
                  score: calc(a, p),
                  code: a.code,
                  dd: a.dd,
                  cards: structuredClone(a.cards),
                  reason: why.trim(),
                });
                a.cards = a.cards.map(() => null);
                a.flags = [];
              }
              a.status = action;
              a.statusReason = why.trim();
              a.published = false;
              a.confirmed = isStatus(action) && action !== "成绩待定";
              a.revision++;
            },
            name +
              " · " +
              (p === 1 ? "成员 " + (g.member + 1) + " · " : "") +
              g.status +
              " → " +
              action +
              " · " +
              why.trim(),
          );
          close();
        }}
      >
        <p>
          {group} · {phase} · 号码 {bib} · {name}
          {p === 1 ? " · 成员 " + (g.member + 1) : ""}
        </p>
      </Form>,
    );
  }
  return (
    <>
      <div className="roundbar deskRound">
        {ctx.selectors}
        <span>
          <FlagBanner /> {ctx.active ? "" : group + " / "} {phase}
        </span>
        <Tag tone={g.paused ? "amber" : "green"}>
          {g.paused ? "比赛暂停" : "比赛进行中"}
        </Tag>
        <div className="spacer" />
        <B
          onClick={() =>
            update(
              (a) => (a.paused = !a.paused),
              g.paused ? "恢复比赛" : "暂停比赛",
            )
          }
        >
          {g.paused ? <Play /> : <Pause />}
          {g.paused ? "恢复比赛" : "暂停比赛"}
        </B>
      </div>
      <div className="maingrid scoringDesk">
        <div className="stack">
          <StartQueue
            ctx={ctx}
            order={order}
            group={group}
            phase={phase}
            feed={feed}
            event={meta.event}
          />
          <Card
            title="本跳控制"
            className="attemptControl"
            extra={
              <Tag tone={marked ? "amber" : "stone"}>
                {bib}号 {name}
                {p === 1 ? " · 成员 " + (g.member + 1) : ""} · {status}
              </Tag>
            }
          >
            <div className="controlActions">
              {Object.entries(attemptStatuses).map(([code, description]) => (
                <B
                  key={code}
                  disabled={g.status === code}
                  onClick={() => mark(code)}
                >
                  {code === description ? code : code + " · " + description}
                </B>
              ))}
              <B onClick={() => mark("重跳")}>重跳</B>
              {marked && <B onClick={() => mark("正常")}>恢复收分</B>}
              <B
                kind="primary"
                disabled={g.paused || !g.confirmed || g.published}
                onClick={publish}
              >
                {g.published ? "已公布" : marked ? "公布状态" : "公布跳分"}
              </B>
            </div>
          </Card>
          <Card
            title="裁判收分"
            className="deskScores"
            extra={
              <span className="fraction">
                <b>{ready}</b> / {ns} 席已收
                <button
                  className="textbtn"
                  onClick={() =>
                    dialog(
                      "本跳分项明细",
                      <Matrix g={g} p={p} admin ctx={ctx} />,
                    )
                  }
                >
                  查看分项 <ArrowUpRight />
                </button>
              </span>
            }
          >
            <div className="seatstrip">
              {g.cards.map((v, i) => (
                <button
                  className={v ? "received" : "pending"}
                  key={i}
                  disabled={marked}
                  onClick={() => editCard(ctx, i, v ? "更正分卡" : "纸单补录")}
                >
                  <strong>J{i + 1}</strong>
                  <b>{v ? v.reduce((a, b) => a + b, 0).toFixed(1) : "—"}</b>
                  <small>
                    {g.flags.includes(i) ? "待核查" : v ? "已收分" : "待提交"}
                  </small>
                </button>
              ))}
            </div>
          </Card>

          {p === 1 && (
            <Card
              title="本队成员进度"
              className="deskTeam"
              extra={
                <Tag tone="stone">
                  已确认合计{" "}
                  {teamResult([
                    ...g.members.slice(0, g.member),
                    g.confirmed ? score : null,
                  ]) ?? "—"}
                </Tag>
              }
            >
              <Table
                headers={["成员", "顺序", "计入成绩"]}
                rows={["女子成员", "男子成员 A", "男子成员 B"].map((x, i) => [
                  x,
                  i + 1,
                  i === g.member
                    ? (score ?? (marked ? g.status : "收分中"))
                    : (g.members[i] ?? "待跳"),
                ])}
              />
            </Card>
          )}
          <Card title="竞赛操作" className="deskOperations">
            <div className="controlActions">
              <B onClick={() => dialog("赛事现场记录", <Protocol ctx={ctx} />)}>
                现场记录
              </B>
              <B
                onClick={() =>
                  dialog("已公布成绩及历史更正", <History ctx={ctx} />)
                }
              >
                历史更正
              </B>
              {p === 2 && (
                <B
                  onClick={() =>
                    dialog(
                      "切换双人席位演示",
                      <Form
                        fields={[
                          ["n", "席位编制", String(ns), ["5", "7"]],
                          [
                            "method",
                            "七席样例舍取算法",
                            "四席求和除二",
                            ["四席求和除二", "去两端取中间两席"],
                          ],
                          [
                            "prec",
                            "乘 DD 前的中间值",
                            "截取一位",
                            ["截取一位", "保留全精度"],
                          ],
                          ["why", "规则或测试样例备注（选填）", "", null, false],
                        ]}
                        submit={(v) => {
                          update((a) => {
                            a.seats = +v.n;
                            a.method = v.method;
                            a.precision = v.prec;
                            a.cards = Array(a.seats).fill(null);
                            a.flags = [];
                            a.confirmed = false;
                            a.published = false;
                            a.revision++;
                          }, "载入独立席位演示 · " + v.why);
                          close();
                        }}
                        label="载入空白演示分卡"
                      />,
                    )
                  }
                >
                  五／七席演示
                </B>
              )}
              <B onClick={() => CD(20)}>
                <Timer />
                {countdown == null ? "20 秒倒计时" : countdown + " 秒"}
              </B>
            </div>
          </Card>
        </div>
        <div className="stack">
          <ReplayPanel
            key={meta.event}
            feed={feed}
            meta={meta}
            archived={state.archived}
          />
          <Card title="下一出场" className="deskNext">
            <div className="next">
              <div>
                <small>
                  {p === 1 && g.member < 2
                    ? "待激活 · " + entrants[g.index][1]
                    : nextIndex != null
                      ? "待激活 · " + entrants[nextIndex][1]
                      : "本轮结束"}
                </small>
                <strong>
                  {(p === 1 && g.member < 2
                    ? name + " · 成员 " + (g.member + 2)
                    : people[p][nextIndex]) || "—"}
                </strong>
              </div>
              <B
                kind="primary"
                disabled={
                  !g.confirmed ||
                  g.paused ||
                  (nextIndex == null && (p !== 1 || g.member === 2))
                }
                onClick={next}
              >
                {marked && !g.published ? "公布状态并激活" : "激活"}{" "}
                <ArrowRight />
              </B>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}
