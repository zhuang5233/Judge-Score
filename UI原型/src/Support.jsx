import React, { useState } from "react";
import { Launcher } from "./Details";
import { B, Tag, Tabs, Card, Table, Form, time, download } from "./common";
export function Support({ state, change, g, p, page, dialog, close, toast }) {
  const [tab, T] = useState(0),
    [q, Q] = useState("");
  let ops = state.office,
    devices = ops.devices || [],
    backups = ops.backups || [];
  if (page === "操作记录")
    return (
      <Card
        title="赛事操作记录"
        extra={<Tag tone="stone">{state.logs.length} 条</Tag>}
      >
        <div className="toolbar">
          <input
            aria-label="筛选操作记录"
            placeholder="按操作、岗位或项目筛选"
            value={q}
            onChange={(e) => Q(e.target.value)}
          />
          <B
            onClick={() =>
              download("操作记录.json", JSON.stringify(state.logs, null, 2))
            }
          >
            导出记录
          </B>
        </div>
        <Table
          headers={["时间", "操作者", "操作与依据", "项目"]}
          rows={state.logs.filter((r) => r.join("").includes(q))}
        />
        {!state.logs.length && <p>演示中的实际操作将记录在这里。</p>}
      </Card>
    );
  function form(title, fields, save, label) {
    dialog(
      title,
      <Form
        fields={fields}
        submit={(v) => {
          save(v);
          close();
        }}
        label={label}
      />,
    );
  }
  return (
    <>
      <Tabs
        items={["设备与席位", "主备机接管", "账号与权限", "离线启动器"]}
        value={tab}
        set={T}
      />
      {tab === 0 ? (
        <Card title="场内终端">
          <div className="toolbar">
            <B
              kind="primary"
              onClick={() =>
                form(
                  "生成岗位入口",
                  [
                    [
                      "seat",
                      "岗位或席位",
                      "J1",
                      [
                        ...g.cards.map((_, i) => "J" + (i + 1)),
                        "裁判长",
                        "播报员",
                      ],
                    ],
                    ["device", "终端名称", ""],
                    ["who", "使用人员", ""],
                  ],
                  (v) =>
                    change((s) => {
                      if (devices.some(d => d.seat === v.seat && d.who === v.who && d.code?.length === 8)) return;
                      s.office.devices = [
                        ...devices.filter((d) => d.seat !== v.seat),
                        {
                          ...v,
                          code: String(
                            Math.floor(10000000 + Math.random() * 90000000),
                          ),
                          paired: false,
                        },
                      ];
                    }, "生成岗位入口 " + v.seat),
                  "生成岗位入口",
                )
              }
            >
              生成岗位入口
            </B>
          </div>
          <Table
            headers={["席位", "设备", "使用人员", "岗位码", "专用地址（示例）", "状态", "操作"]}
            rows={devices.map((d, i) => [
              d.seat,
              d.device,
              d.who,
              d.code,
              d.code?.length === 8 ? "https://venue.example/" + d.code : "重新生成入口",
              d.paired ? "已使用" : "待首次使用",
              <B
                onClick={() => {
                  change(
                    (s) => {
                      if (d.paired) s.office.devices.splice(i, 1);
                      else s.office.devices[i].paired = true;
                    },
                    (d.paired ? "撤销" : "模拟绑定") + d.seat,
                  );
                }}
              >
                {d.paired ? "撤销入口" : "模拟绑定"}
              </B>,
            ])}
          />
          {!devices.length && (
            <p>当前演示使用本机虚拟席位。可以创建配对记录和模拟换机。</p>
          )}
        </Card>
      ) : tab === 1 ? (
        <>
          <Card title="主机服务" extra={<Tag tone="stone">本机模拟</Tag>}>
            <Table
              headers={["服务", "检查范围", "状态"]}
              rows={[
                ["计分服务", "主机任期、局域网证书", "模拟在线"],
                ["PostgreSQL 18", "最近回执、可写主机", "模拟在线"],
                [
                  "备机与介质",
                  "同系统、同架构、同发行包",
                  ops.takeover ? "已模拟接管" : "演练环境",
                ],
              ]}
            />
          </Card>
          <Card title="备机接管演练">
            <div className="toolbar">
              <B
                kind="primary"
                onClick={() =>
                  change((s) => {
                    s.office.backups = [
                      {
                        when: time(),
                        id: Date.now(),
                        games: structuredClone(s.games),
                        title: s.title,
                        rules: structuredClone(s.rules),
                        versions: structuredClone(s.versions),
                        office: structuredClone({ ...s.office, backups: [] }),
                      },
                      ...backups,
                    ];
                  }, "创建演示恢复点")
                }
              >
                建立恢复点
              </B>
            </div>
            <Table
              headers={["恢复时间", "赛事", "核对与接管"]}
              rows={backups.map((b) => [
                b.when,
                b.title,
                <B
                  onClick={() =>
                    form(
                      "恢复点核对与模拟接管",
                      [
                        ["host", "主备配对", "同系统、同架构、同版本"],
                        ["receipt", "最后有效回执和缺口说明", ""],
                        [
                          "isolate",
                          "隔离原主机",
                          "已核对原主机停止写入",
                          ["已核对原主机停止写入"],
                        ],
                      ],
                      (v) =>
                        change((s) => {
                          s.games = structuredClone(b.games);
                          s.rules = b.rules;
                          s.versions = b.versions;
                          s.title = b.title;
                          s.office = { ...b.office, backups, takeover: true };
                        }, "模拟接管 · " + v.receipt),
                      "应用到演示数据",
                    )
                  }
                >
                  检查与恢复
                </B>,
              ])}
            />
          </Card>
        </>
      ) : tab === 3 ? (
        <Card title="本地主机启动器">
          <Launcher ctx={{ state, change, toast }} />
        </Card>
      ) : (
        <Card title="岗位授权">
          <div className="toolbar">
            <B
              onClick={() =>
                form(
                  "登记演示账号",
                  [
                    ["name", "姓名", ""],
                    [
                      "role",
                      "软件岗位",
                      "评分裁判",
                      ["管理员", "评分裁判", "裁判长", "播报员／大屏"],
                    ],
                  ],
                  (v) =>
                    change(
                      (s) =>
                        (s.office.accounts = [v, ...(s.office.accounts || [])]),
                      "登记账号 " + v.name,
                    ),
                )
              }
            >
              登记账号
            </B>
          </div>
          <Table
            headers={["姓名／岗位", "权限范围"]}
            rows={[
              ["管理员", "建赛、编排、补录、改分、发布和恢复"],
              ["评分裁判", "仅本席首次提交"],
              ["裁判长", "标记核查、首次确认"],
              ["播报员／大屏", "读取公开赛况"],
              ...(ops.accounts || []).map((x) => [x.name, x.role]),
            ]}
          />
        </Card>
      )}
    </>
  );
}
