import React from "react";
import { B, Field } from "./common";

const layout = [
  [
    "jury",
    "仲裁委员会",
    ["职务", "姓名", "单位／国家"],
    [
      ["技术代表", "", ""],
      ["裁判长", "", ""],
      ["竞赛长", "", ""],
    ],
  ],
  [
    "officials",
    "赛事官员",
    ["职务", "姓名", "单位／国家"],
    [
      ["赛事主任", "", ""],
      ["场地长", "", ""],
    ],
  ],
  [
    "judges",
    "评分裁判",
    ["席位", "姓名", "单位／国家"],
    Array.from({ length: 5 }, (_, i) => ["J" + (i + 1), "", ""]),
  ],
  [
    "course",
    "场地技术数据",
    ["区段／跳台", "距离（m）", "高度（m）", "坡度（°）"],
    [
      "助滑道",
      "台面",
      "着陆坡",
      "跳台 1",
      "跳台 2",
      "跳台 3",
      "跳台 4",
      "跳台 5",
    ].map((x) => [x, "", "", ""]),
  ],
  [
    "schedule",
    "比赛日程",
    ["组别", "轮次", "日期", "开始时间", "结束时间"],
    [],
  ],
  [
    "conditions",
    "现场天气",
    [
      "组别",
      "轮次",
      "观测时间",
      "天气",
      "气温（°C）",
      "雪温（°C）",
      "风向",
      "风速（km/h）",
    ],
    [],
  ],
];
const basic = [
  ["number", "赛事编号"],
  ["season", "赛季"],
  ["city", "城市／国家或地区"],
  ["site", "场地名称"],
  ["start", "比赛开始时间", "time"],
  ["end", "比赛结束时间", "time"],
  ["host", "主办／承办单位"],
];
export function FactsEditor({ value = {}, onChange }) {
  const set = (key, v) => onChange({ ...value, [key]: v });
  return (
    <div className="facts">
      <div className="formgrid">
        {basic.map(([k, label, type]) => (
          <Field
            key={k}
            label={label}
            type={type || "text"}
            value={value[k] || ""}
            onChange={(e) => set(k, e.target.value)}
          />
        ))}
      </div>
      {layout.map(([key, name, cols, defaults]) => {
        const rows = value[key] ?? defaults;
        return (
          <details key={key}>
            <summary>
              {name}
              <small>
                {
                  rows.filter((r) =>
                    r.some(
                      (v, i) =>
                        v &&
                        (i > 0 || key === "conditions" || key === "schedule"),
                    ),
                  ).length
                }{" "}
                条已填写
              </small>
            </summary>
            <div className="tableScroll">
              <table>
                <thead>
                  <tr>
                    {cols.map((c) => (
                      <th key={c}>{c}</th>
                    ))}
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      {cols.map((col, j) => (
                        <td key={col}>
                          <input
                            aria-label={name + " 第" + (i + 1) + "行 " + col}
                            value={r[j] || ""}
                            type={
                              key === "schedule" && j === 2
                                ? "date"
                                : (key === "schedule" && j > 2) ||
                                    (key === "conditions" && j === 2)
                                  ? "time"
                                  : "text"
                            }
                            onChange={(e) =>
                              set(
                                key,
                                rows.map((row, idx) =>
                                  idx !== i
                                    ? row
                                    : row.map((v, k) =>
                                        k === j ? e.target.value : v,
                                      ),
                                ),
                              )
                            }
                          />
                        </td>
                      ))}
                      <td>
                        <B
                          onClick={() =>
                            set(
                              key,
                              rows.filter((_, idx) => i !== idx),
                            )
                          }
                        >
                          移除
                        </B>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <B onClick={() => set(key, [...rows, cols.map(() => "")])}>
              添加一行
            </B>
          </details>
        );
      })}
    </div>
  );
}
export function factsRows(facts = {}) {
  return [
    ...basic.filter(([k]) => facts[k]).map(([k, l]) => [l, String(facts[k])]),
    ...layout.flatMap(([key, name, cols]) =>
      (facts[key] || [])
        .filter((row) => row.slice(1).some(Boolean))
        .map((row) => [
          name,
          row
            .map((v, i) => (v ? (key === "conditions" && i === 7 && facts.windUnit ? "风速（"+facts.windUnit+"）" : cols[i]) + " " + v : ""))
            .filter(Boolean)
            .join("　"),
        ]),
    ),
  ];
}
export function roundFacts(facts, group, phase) {
  const match = (row) =>
    (!row[0] || row[0] === group) && (!row[1] || row[1] === phase);
  return {
    schedule: (facts?.schedule || []).filter(match).at(-1),
    weather: (facts?.conditions || []).filter(match).at(-1),
  };
}

const sharedFields = [
  ["start", "竞赛开始时间", "datetime-local"], ["end", "竞赛结束时间", "datetime-local"],
  ["measured", "天气观测时间", "datetime-local"], ["weather", "天气", "text"],
  ["air", "气温（℃）", "number"], ["snow", "雪温（℃）", "number"],
  ["direction", "风向", "text"], ["wind", "风速（米／秒）", "number"],
];
const panelSections = ["jury", "officials", "judges"];
const personKey = (section, row) => JSON.stringify([section, row[0], row[1], row[2]]);

export function PersonalConditions({ group, facts, onChange }) {
  const values = group.personalConditions || {};
  const selected = values.panel || [];
  const update = (key, value) => onChange({ ...values, [key]: value });
  return <fieldset className="ruleblock">
    <legend>{group.name} · 个人赛共用设置</legend>
    <div className="formgrid">{sharedFields.map(([key, label, type]) =>
      <Field key={key} label={label} type={type} step={type === "number" ? "any" : undefined}
        value={values[key] ?? ""} onChange={e => update(key,e.target.value)} />
    )}</div>
    <strong>技术官员与评分裁判</strong>
    <div className="toolbar">{panelSections.flatMap(section =>
      (facts?.[section] || []).filter(row => row[1]).map(row => {
        const key = personKey(section,row);
        return <label key={key}><input type="checkbox" checked={selected.includes(key)}
          onChange={e => update("panel", e.target.checked ? [...selected,key] : selected.filter(id => id !== key))} />
          {row[0]} {row[1]}</label>;
      })
    )}</div><small>留空时沿用本场人员名单。</small>
  </fieldset>;
}

export function factsForReport(facts, group, phase) {
  const values = group?.personalConditions;
  if (group?.kind !== 0 || !values) return facts;
  const result = { ...facts };
  const prior = roundFacts(facts,group.name,phase);
  const schedule = [...(prior.schedule || [group.name,phase,"","",""])];
  if ("start" in values) [schedule[2],schedule[3]] = values.start.split("T");
  if ("end" in values) {
    const [date,time] = values.end.split("T");
    schedule[4] = date && date !== schedule[2] ? values.end.replace("T"," ") : time || "";
  }
  const weather = [...(prior.weather || [group.name,phase,"","","","","",""])];
  ["measured","weather","air","snow","direction","wind"].forEach((key,i) => {
    if (key in values) weather[i+2] = values[key].replace("T"," ");
  });
  result.schedule = [[group.name,phase,...schedule.slice(2)]];
  result.conditions = [[group.name,phase,...weather.slice(2)]];
  if ("wind" in values) result.windUnit = "米／秒";
  if (values.panel?.length) {
    for (const section of panelSections)
      result[section] = (facts[section] || []).filter(row => values.panel.includes(personKey(section,row)));
  }
  return result;
}
