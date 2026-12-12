import { FactsEditor, PersonalConditions } from "./EventFacts";
import { beginEvent, eventKey, creationDraft } from "./EventLibrary";
import React, { useState } from "react";
import {
  Plus,
  ArrowRight,
  ArrowUp,
  Trash,
  FloppyDisk,
  LockSimple,
  FlagBanner,
} from "@phosphor-icons/react";
import { projects, Field, B, Card, Tag, Tabs, Form, Table } from "./common";
const round = () => ({
  name: "",
  jumps: "1",
  use: "最好一跳",
  carry: "本轮",
  order: "抽签",
  mode: "结束并排名",
  quota: "",
  tie: "共同晋级",
  short: "按实有人数晋级",
  to: "",
  extra: [],
});
const blank = (state) => ({
  eventId: eventKey(state),
  facts: {},
  title: state.title,
  venue: "",
  date: "",
  scope: "正式",
  groups: [],
});
const rulesFor = () => ({
  rounds: [],
  source: "",
  tie: "",
  limit: "",
  elig: "",
  dd: "FIS DD 2023-06-23",
  roster: "",
  panel: "五席",
  precision: "",
  evidence: "",
});
const opts = (list, v, change) => (
  <select value={v} onChange={(e) => change(e.target.value)}>
    {list.map((x) => (
      <option key={x}>{x}</option>
    ))}
  </select>
);
export function Setup({
  state,
  change,
  toast,
  dialog,
  close,
  p,
  go,
  creating,
}) {
  const [draft, D] = useState(() =>
      structuredClone(
        (creating
          ? creationDraft(state)
          : state.draft !== creationDraft(state) && state.draft) ||
          (state.rules.event
            ? { ...state.rules.event, eventId: eventKey(state) }
            : blank(state)),
      ),
    ),
    [step, S] = useState(0),
    [sel, G] = useState(0),
    [errors, E] = useState(""),
    [groupName, N] = useState("男子成年组"),
    [kind, K] = useState(0),
    [ruleTab, RT] = useState(0);
  const gr = draft.groups[sel];
  function storeDraft(s, value) {
    const pending = creationDraft(s);
    if (pending === s.draft && pending) {
      s.newEventDraft = pending;
      s.draft = null;
    }
    s[creating ? "newEventDraft" : "draft"] = value;
  }
  function patch(fn) {
    let x = structuredClone(draft);
    fn(x);
    D(x);
    E("");
    change((s) => storeDraft(s, x));
  }
  const groupSet = (key, val) => patch((x) => (x.groups[sel][key] = val)),
    setRound = (i, k, v) => patch((x) => (x.groups[sel].rounds[i][k] = v));
  function check() {
    if (!draft.title.trim() || !draft.date || !draft.venue.trim())
      return "请填写赛事名称、地点和日期";
    if (!draft.groups.length) return "请添加至少一个项目组别";
    for (const g of draft.groups) {
      const fail = (s) => g.name + " · " + s;
      if (!g.source.trim() || !g.dd.trim() || !g.tie.trim() || !g.rounds.length)
        return fail("请填写规程依据、DD 版本、判平顺序并添加轮次");
      if (g.kind === 2 && (!g.precision || !g.evidence))
        return fail("请填写双人同步的中间精度和复算依据");
      for (const [i, r] of g.rounds.entries()) {
        if (!r.name.trim() || !Number.isInteger(+r.jumps) || +r.jumps < 1)
          return fail("第 " + (i + 1) + " 轮名称或跳数无效");
        if (
          r.mode === "按名次取前 N" &&
          (!Number.isInteger(+r.quota) || +r.quota < 1)
        )
          return fail(r.name + " 缺少有效晋级名额");
        if (
          i === g.rounds.length - 1
            ? r.mode !== "结束并排名"
            : r.mode === "结束并排名" ||
              !Number.isInteger(+r.to) ||
              +r.to <= i + 1 ||
              +r.to > g.rounds.length
        )
          return fail(r.name + " 晋级去向无效");
      }
    }
    return "";
  }
  function internationalPair() {
    const stages = [
      {
        ...round(),
        name: "F1",
        mode: "按名次取前 N",
        quota: "6",
        to: "2",
        order: "抽签",
      },
      { ...round(), name: "F2", order: "上轮逆序" },
    ];
    patch((x) =>
      Object.assign(x.groups[sel], {
        rounds: stages,
        source: "FIS ICR 4604、4606；无资格赛的 F1/F2 示例",
      }),
    );
  }
  function seed() {
    groupSet("rounds", [
      {
        ...round(),
        name: "预赛",
        jumps: "2",
        mode: "按名次取前 N",
        quota: gr.kind === 1 ? "4" : "6",
        to: "2",
      },
      { ...round(), name: "决赛", order: "上轮逆序" },
    ]);
  }
  function validateRoutes() {
    for (const group of draft.groups) {
      for (const [idx, r] of group.rounds.entries()) {
        for (const link of r.extra || []) {
          if (
            !Number.isInteger(+link.target) ||
            +link.target <= idx + 1 ||
            +link.target > group.rounds.length ||
            !Number.isInteger(+link.quota) ||
            +link.quota <= 0 ||
            !Number.isInteger(+link.priority) ||
            +link.priority <= 0
          )
            return (
              group.name + " · " + r.name + " 的补充晋级路线缺少有效去向或名额"
            );
        }
      }
    }
    return "";
  }
  function finish() {
    let err = check() || validateRoutes();
    if (err) {
      E(err);
      return;
    }
    dialog(
      "锁定本场规则",
      <Form
        fields={[["why", "建赛或修订依据（选填）", "", null, false]]}
        label="确认锁定"
        submit={(v) => {
          change((s) => {
            if (creating) beginEvent(s, draft);
            else if (s.draft && s.draft === creationDraft(s))
              s.newEventDraft = s.draft;
            s.ruleHistory ??= [];
            if (s.rules.event)
              s.ruleHistory.unshift({
                version: s.rules.version,
                event: structuredClone(s.rules.event),
              });
            s.rules = {
              event: structuredClone(draft),
              version: (s.rules.version || 0) + 1,
              active: {},
            };
            draft.groups.forEach((g) => {
              s.rules.active[g.kind] ??= g.rounds;
            });
            s.project = draft.groups[0].kind;
            s.groupNames = {};
            s.title = draft.title;
            s.draft = null;
          }, "锁定赛事规则 · " + v.why);
          close();
          if (creating) go("本场资料与规则");
          toast("赛事规则已锁定");
        }}
      />,
    );
  }
  return (
    <>
      <div className="toolbar">
        <Tag tone="stone">
          {draft.eventId === eventKey(state) && state.rules.event
            ? "已锁定 v" + state.rules.version
            : creating
              ? "新建比赛草稿"
              : "本场规则草稿"}
        </Tag>
        <B
          onClick={() =>
            dialog(
              "规则版本与影响范围",
              <>
                <Table
                  headers={["版本", "赛事", "适用组与轮次"]}
                  rows={[
                    ...(state.rules.event ? [state.rules] : []),
                    ...(state.ruleHistory || []),
                  ].map((v) => [
                    "v" + v.version,
                    v.event.title,
                    v.event.groups
                      .map(
                        (gr) =>
                          gr.name +
                          " · " +
                          gr.rounds.map((r) => r.name).join(" → "),
                      )
                      .join("；"),
                  ])}
                />
                <p>
                  调整后核对晋级单位、下一轮出场单和已发布成绩。已经出场的选手与原始分卡按历史版本保留。
                </p>
              </>,
            )
          }
        >
          规则版本
        </B>
        <B onClick={() => go("赛事库与备份")}>返回赛事库</B>
      </div>
      <div className="steps">
        {["赛事信息", "项目与组别", "本场比赛规则", "预览与锁定"].map(
          (x, i) => (
            <button
              key={x}
              className={i === step ? "on" : ""}
              onClick={() => S(i)}
            >
              <b>{i + 1}</b>
              {x}
            </button>
          ),
        )}
      </div>
      <Card
        title={
          [
            "赛事基本信息",
            "设置项目与组别",
            "逐组创建比赛规则",
            "核对比赛规则",
          ][step]
        }
        extra={<Tag tone="stone">管理员</Tag>}
      >
        {step === 0 ? (
          <>
            <div className="formgrid">
              {[
                ["title", "赛事名称"],
                ["venue", "比赛地点"],
                ["date", "比赛日期"],
              ].map(([k, n]) => (
                <Field
                  key={k}
                  label={n}
                  type={k === "date" ? "date" : "text"}
                  value={draft[k]}
                  onChange={(e) => patch((x) => (x[k] = e.target.value))}
                />
              ))}
              <Field label="数据用途">
                {opts(["正式", "训练", "测试"], draft.scope, (v) =>
                  patch((x) => (x.scope = v)),
                )}
              </Field>
            </div>
            <FactsEditor
              value={draft.facts}
              onChange={(f) => patch((x) => (x.facts = f))}
            />
          </>
        ) : step === 1 ? (
          <>
            <div className="formgrid">
              <Field label="项目">
                <select value={kind} onChange={(e) => K(+e.target.value)}>
                  {projects.map((x, i) => (
                    <option key={i} value={i}>
                      {x}
                    </option>
                  ))}
                </select>
              </Field>
              <Field
                label="组别名称"
                value={groupName}
                onChange={(e) => N(e.target.value)}
              />
            </div>
            <B
              onClick={() => {
                if (
                  !groupName.trim() ||
                  draft.groups.some(
                    (g) => g.name === groupName && g.kind === kind,
                  )
                )
                  return E("组别名称为空或重复");
                patch((x) =>
                  x.groups.push({ ...rulesFor(), name: groupName, kind }),
                );
                G(draft.groups.length);
              }}
            >
              <Plus />
              添加项目组别
            </B>
            <Table
              headers={["项目", "组别", "轮次"]}
              rows={draft.groups.map((g) => [
                projects[g.kind],
                g.name,
                g.rounds.length,
              ])}
            />
          </>
        ) : step === 2 ? (
          gr ? (
            <>
              <label className="pick">
                规则所属组{" "}
                <select value={sel} onChange={(e) => G(+e.target.value)}>
                  {draft.groups.map((g, i) => (
                    <option value={i} key={i}>
                      {projects[g.kind]} · {g.name}
                    </option>
                  ))}
                </select>
              </label>
              <Tabs
                items={["轮次与晋级", "资格与计分", "复制规则"]}
                value={ruleTab}
                set={RT}
              />
              {ruleTab === 0 ? (
                <>
                  {gr.kind === 0 && <PersonalConditions group={gr} facts={draft.facts}
                    onChange={value => groupSet("personalConditions",value)} />}
                  <div className="toolbar">
                    <B
                      onClick={() =>
                        groupSet("rounds", [...gr.rounds, round()])
                      }
                    >
                      <Plus />
                      添加轮次
                    </B>
                    <B onClick={seed}>载入预决赛示例</B>
                    {gr.kind === 2 && (
                      <B onClick={internationalPair}>载入 F1 / F2 模板</B>
                    )}
                  </div>
                  {!gr.rounds.length && (
                    <p>本组尚无轮次。可从单轮决赛开始编排。</p>
                  )}
                  {gr.rounds.map((r, i) => (
                    <div className="ruleblock" key={i}>
                      <div className="toolbar">
                        <h3>第 {i + 1} 轮</h3>
                        <B
                          disabled={!i}
                          onClick={() =>
                            patch((x) => {
                              let a = x.groups[sel].rounds;
                              [a[i], a[i - 1]] = [a[i - 1], a[i]];
                            })
                          }
                        >
                          <ArrowUp />
                          上移
                        </B>
                        <B
                          onClick={() =>
                            patch((x) => x.groups[sel].rounds.splice(i, 1))
                          }
                        >
                          <Trash />
                          移除
                        </B>
                      </div>
                      <div className="formgrid">
                        {[
                          ["name", "轮次名称"],
                          ["jumps", "每参赛单位跳数"],
                          ["use", "取分方式", ["最好一跳", "累计"]],
                          ["carry", "成绩来源"],
                          [
                            "order",
                            "出场顺序",
                            ["抽签", "沿用原序", "上轮名次顺序", "上轮逆序"],
                          ],
                          [
                            "mode",
                            "晋级方式",
                            ["结束并排名", "全员进入", "按名次取前 N"],
                          ],
                          ...(r.mode !== "结束并排名"
                            ? [["to", "目标轮次序号"]]
                            : []),
                          ...(r.mode === "按名次取前 N"
                            ? [
                                [
                                  "quota",
                                  "晋级名额（" +
                                    ["人", "队", "对"][gr.kind] +
                                    "）",
                                ],
                              ]
                            : []),
                          [
                            "tie",
                            "末位同分",
                            ["共同晋级", "管理员登记现场决定"],
                          ],
                          [
                            "short",
                            "人数不足",
                            ["按实有人数晋级", "管理员登记现场决定"],
                          ],
                        ].map(([k, l, o]) => (
                          <Field key={k} label={l}>
                            {o ? (
                              opts(o, r[k], (v) => setRound(i, k, v))
                            ) : (
                              <input
                                value={r[k]}
                                onChange={(e) => setRound(i, k, e.target.value)}
                              />
                            )}
                          </Field>
                        ))}
                      </div>
                      {(r.extra || []).map((link, j) => (
                        <div className="formgrid" key={j}>
                          {[
                            ["target", "补充名额的目标轮次序号"],
                            ["quota", "可用名额"],
                            ["priority", "录取优先顺序"],
                          ].map(([k, l]) => (
                            <Field
                              key={k}
                              label={l}
                              type="number"
                              min="1"
                              value={link[k]}
                              onChange={(e) =>
                                patch(
                                  (x) =>
                                    (x.groups[sel].rounds[i].extra[j][k] =
                                      e.target.value),
                                )
                              }
                            />
                          ))}
                          <B
                            onClick={() =>
                              patch((x) =>
                                x.groups[sel].rounds[i].extra.splice(j, 1),
                              )
                            }
                          >
                            移除补充路线
                          </B>
                        </div>
                      ))}
                      {i < gr.rounds.length - 1 && (
                        <B
                          onClick={() =>
                            patch((x) => {
                              const rr = x.groups[sel].rounds[i];
                              rr.extra = [
                                ...(rr.extra || []),
                                {
                                  target: String(gr.rounds.length),
                                  quota: "1",
                                  priority: String((rr.extra?.length || 0) + 2),
                                },
                              ];
                            })
                          }
                        >
                          添加补充晋级路线（排除已入围者）
                        </B>
                      )}
                    </div>
                  ))}
                </>
              ) : ruleTab === 1 ? (
                <div className="formgrid">
                  {[
                    ["source", "本场规程及条款"],
                    ["dd", "DD 库版本"],
                    ["tie", "逐级判平顺序"],
                    ["elig", "年龄、性别与外部资格"],
                    ["limit", "跳台、动作限制与重复条件"],
                    ["roster", "正选、替补、锁名单和退赛计入办法"],
                    ...(gr.kind === 2
                      ? [
                          ["panel", "五席／七席"],
                          ["precision", "中间精度、舍取顺序与组合 DD"],
                          ["evidence", "复算样例与书面依据"],
                        ]
                      : []),
                  ].map(([k, l]) => (
                    <Field
                      key={k}
                      label={l}
                      value={gr[k]}
                      onChange={(e) => groupSet(k, e.target.value)}
                    />
                  ))}
                </div>
              ) : (
                <>
                  <p>复制后，目标组使用独立规则副本。</p>
                  <B
                    disabled={
                      draft.groups.filter((g) => g.kind === gr.kind).length < 2
                    }
                    onClick={() =>
                      patch((x) => {
                        x.groups = x.groups.map((g, i) =>
                          i === sel || g.kind !== gr.kind
                            ? g
                            : { ...structuredClone(gr), name: g.name, personalConditions: g.personalConditions },
                        );
                      })
                    }
                  >
                    将本组规则套用到同项目各组
                  </B>
                  {[
                    ...(state.rules.event?.groups || []),
                    ...draft.groups.filter((_, i) => i !== sel),
                  ].map((g, i) => (
                    <B
                      key={i}
                      onClick={() =>
                        patch((x) => {
                          x.groups[sel] = {
                            ...structuredClone(g),
                            personalConditions: gr.personalConditions,
                            name: gr.name,
                            kind: gr.kind,
                          };
                        })
                      }
                    >
                      复制 {projects[g.kind]} · {g.name}
                    </B>
                  ))}
                  <B onClick={seed}>从预决赛模板复制轮次</B>
                </>
              )}
            </>
          ) : (
            <p>请先在“项目与组别”添加本场组别。</p>
          )
        ) : (
          <>
            <h3>{draft.title || "尚未填写赛事名称"}</h3>
            <Table
              headers={["项目组别", "轮次与晋级", "依据"]}
              rows={draft.groups.map((g) => [
                projects[g.kind] + " · " + g.name,
                g.rounds
                  .map(
                    (r) =>
                      r.name +
                      " " +
                      r.jumps +
                      " 跳 · " +
                      r.mode +
                      (r.mode === "按名次取前 N" ? " " + r.quota : ""),
                  )
                  .join(" → "),
                g.source || "缺少依据",
              ])}
            />
            <p className="notice">
              {check() ||
                validateRoutes() ||
                "全部组别规则通过结构校验，可锁定规则。"}
            </p>
          </>
        )}
        {errors && (
          <p role="alert" className="notice">
            {errors}
          </p>
        )}
        <div className="actions">
          <B
            onClick={() => {
              change((s) => storeDraft(s, draft));
              toast("已保存建赛草稿");
            }}
          >
            <FloppyDisk />
            保存草稿
          </B>
          {step < 3 ? (
            <B kind="primary" onClick={() => S(step + 1)}>
              下一步 <ArrowRight />
            </B>
          ) : (
            <B kind="primary" onClick={finish}>
              <LockSimple />
              完成建赛并锁定
            </B>
          )}
        </div>
      </Card>
    </>
  );
}
