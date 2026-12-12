import React, { useState } from "react";
import {
  Card,
  Table,
  Tabs,
  Tag,
  B,
  Field,
  currentResult,
  isStatus,
  projects,
} from "./common";
export function Advancement({
  state,
  p,
  g,
  active,
  group,
  phase,
  name,
  change,
  toast,
}) {
  const [tab, T] = useState(0),
    [reason, R] = useState("");
  const round = active?.rounds[0] || {
    mode: "按名次取前 N",
    quota: p === 1 ? 4 : 6,
    tie: "共同晋级",
    short: "按实有人数晋级",
  };
  const raw = [...g.history];
  const now = currentResult(g, p);
  if (now != null) raw.push({ name, score: now });
  const ranking = raw
    .filter((x) => x.score != null && Number.isFinite(Number(x.score)))
    .sort((a, b) => Number(b.score) - Number(a.score));
  const statusRows = raw.filter((x) => isStatus(x.score));
  const quota =
    round.mode === "全员进入"
      ? ranking.length
      : Math.max(0, Number(round.quota) || 0);
  const cutoff = ranking[quota - 1]?.score;
  const unresolved =
    ranking.length > quota &&
    quota > 0 &&
    Number(ranking[quota].score) === Number(cutoff);
  const key = JSON.stringify([p, group, phase]);
  const [manual, M] = useState([]);
  const included = (x, i) =>
    i < quota ||
    (unresolved &&
      Number(x.score) === Number(cutoff) &&
      round.tie === "共同晋级");
  const inList = ranking.filter((x, i) =>
    unresolved && round.tie !== "共同晋级" && Number(x.score) === Number(cutoff)
      ? manual.includes(x.name)
      : included(x, i),
  );
  const old = state.office.advances?.[key];
  return (
    <>
      <Tabs items={["阶段排名", "晋级预览", "判平依据"]} value={tab} set={T} />
      <Card
        title={["已确认阶段成绩", "按本组规则预演晋级", "同分比较顺序"][tab]}
        extra={
          <Tag tone="stone">
            {group} · {phase}
          </Tag>
        }
      >
        {tab === 2 ? (
          <>
            <p>
              {active?.tie ||
                (p === 2
                  ? "同步性分 → 双人合计分项"
                  : p === 1
                    ? "预赛队分 → 成员跳分降序"
                    : "动作质量 → 空中动作 → 落地 → 较低 DD")}
            </p>
            <p>
              比较顺序及原始分量随规则版本保存。演示排名按已确认的展示分排列，相同值显示并列。
            </p>
          </>
        ) : (
          <>
            {tab === 1 && (
              <p className="notice">
                {round.mode}　计划名额 {quota} {["人", "队", "对"][p]}　已确认{" "}
                {ranking.length}　预演入围 {inList.length}。末位同分执行“
                {round.tie}”。
              </p>
            )}
            <Table
              headers={[
                "名次",
                "参赛单位",
                "已确认成绩",
                tab ? "预演结果" : "阶段",
              ]}
              rows={[
                ...ranking.map((x, i) => [
                  1 +
                    ranking.findIndex(
                      (y) => Number(y.score) === Number(x.score),
                    ),
                  x.name,
                  Number(x.score).toFixed(2),
                  !tab
                    ? phase
                    : round.mode === "结束并排名"
                      ? "结束排名"
                      : inList.includes(x)
                        ? "入围"
                        : "未入围",
                ]),
                ...statusRows.map((x) => [
                  "—",
                  x.name,
                  x.score,
                  tab ? "—" : phase,
                ]),
              ]}
            />
            {!ranking.length && !statusRows.length && (
              <p>
                尚无阶段成绩。个人与双人以已确认跳分预演，混团须待本队成员全部结束后进入队伍排名。
              </p>
            )}
            {tab === 1 && round.mode !== "结束并排名" && (
              <>
                {unresolved && round.tie !== "共同晋级" && (
                  <div>
                    <h3>末位同分现场决定</h3>
                    {ranking
                      .filter((x) => Number(x.score) === Number(cutoff))
                      .map((x) => (
                        <label key={x.name}>
                          <input
                            type="checkbox"
                            checked={manual.includes(x.name)}
                            onChange={(e) =>
                              M(
                                e.target.checked
                                  ? [...manual, x.name]
                                  : manual.filter((n) => n !== x.name),
                              )
                            }
                          />
                          {x.name}{" "}
                        </label>
                      ))}
                  </div>
                )}
                <Field
                  label="核对备注（选填）"
                  value={reason}
                  onChange={(e) => R(e.target.value)}
                />
                <div className="actions">
                  <B
                    kind="primary"
                    disabled={!ranking.length}
                    onClick={() => {
                      change((s) => {
                        s.office.advances ??= {};
                        s.office.advances[key] = {
                          names: inList.map((x) => x.name),
                          reason,
                          quota,
                          revision: (old?.revision || 0) + 1,
                        };
                      }, "核对晋级预览 · " + reason);
                      toast("已保存本组晋级预览");
                    }}
                  >
                    保存预览名单
                  </B>
                </div>
                {old && (
                  <p>
                    已保存 v{old.revision}　{old.names.join("、")}　｜　
                    {old.reason}
                  </p>
                )}
              </>
            )}
          </>
        )}
      </Card>
    </>
  );
}
