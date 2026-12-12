# GSS 本地软件包研读与借鉴建议

研读日期：2026-12-06。

## 范围与结论

本次只读检查 `/Users/mrzhuang/Desktop/FIS 比赛软件/Fss_20280818_DD2027_Repeat` 内的配置、菜单、报表模板和程序组件，并对照当前计分系统源码。没有运行 GSS、打开其赛事数据库、修改计分程序或比赛数据。下列“确认”指文件内容确认，不代表在 GSS 界面中完成了操作测试。

最有价值的新资料是空中技巧原始 FastReport 模板，尤其是此前缺少样张的出发单。建议先用这些模板校准现有三类表单，再核对轮次申报与正式结果之间的关系；继续保持现有跨平台技术栈，不因发现 GSS 组件而整体改写。

## 1. 版本及材料边界

- `Version.txt` 明确写着 `2026.08.18 A`。文件夹名称中的 `20280818` 不作为程序版本依据。
- `FreestyleSolution.exe.config` 声明 `.NET Framework 4.8.1`。目录中包含 Windows 桌面程序与依赖；本次没有验证它在当前 Mac 上的可运行性。
- 文件夹名中的 `DD2027`、`Repeat`，以及 `markInMultipeRunsPatch.7z` 文件名，不能证明具体 DD 数值、动作重复办法或补丁已应用。目录中未找到可直接按 CSV/JSON 读取的完整空中技巧 DD 表。
- `Settings/Settings.ini` 留有外部 Windows 盘上的 `.sdf` 数据库路径；目标软件包内没有找到该数据库。因此不能从这个软件包复原一场真实比赛的保存状态。
- `Settings_OTHER`、`Reports_OTHER`、`Reports_OWG` 是并存的配置或模板集合。配置引用了模板文件名，但本次未确认运行时的目录选择及查找顺序，不能把某个集合一概认作当前启用版本。
- 只记录必要业务参数；配置中的账号、连接凭据和通信目标不收入本记录。

## 2. 报表：这次新增的直接依据

目录共有 229 个 `.frx` 文件：`Reports` 66 个、`Reports_OTHER` 95 个、`Reports_OWG` 68 个。这里面包含其他项目及重复变体，不是需要增加的功能清单。

| 文件依据 | 已确认的内容 | 对现有系统的意义 |
|---|---|---|
| `Settings/ae_startlist.xml`、`Reports_OWG/C51.frx`、`Reports_OTHER/C51.frx` | 同一个 C51 模板通过 `C51A1`、`C51A2` 切换普通出发单及带动作计划的出发单；包含 `StartList.JC1`、`JC1_Score`、`KickerNr1`，对应动作、DD、台号 | 补足出发单的原始排版依据。继续使用用户已确认的字段，不引入额外积分、种子排名等列 |
| `Settings/ae_resultlist.xml`、`Reports_OWG/C73A.frx` | 分轮表内同时含身份、J1—J5 分项、有效分、动作/DD、跳分、Tie，以及 Qualified 分隔区 | 与已定稿的“裁判小分嵌入分轮表”一致。可直接核对列位、字重、计入分和晋级分区 |
| `Reports_OWG/C74A1_T.frx`、`Reports_OTHER/C74A1_T.frx` | 总表使用 Air、Form、LDG、Total、动作、DD、成绩、Tie；模板按阶段/轮次分隔，不展开同样的五席小分矩阵 | 总成绩应保持阶段归属及采用成绩的来源，不把所有跳分混排成一个榜单 |
| `Settings/ta_startlist.xml`、`ta_resultlist.xml`、`Reports_OWG/C73AT.frx` | 团体有自己的出发及成绩配置，模板区分成员成绩与 Team Total | 支持“个人、混团分别编排和出成绩，共用基础资料”的方向。不能用个人身份替代整个队伍 |
| `Reports_OWG/Master2020.frx` 及各表 `BaseReport` 属性 | 共用母版，包含页眉、页脚、执裁名单、场地、天气、图例等区块；子表提供不同数据布局 | 沿用现有共用页眉、页脚和资料区，减少三类表单之间的漂移 |
| C73A 内 `GroupHeaderBand KeepTogether=true`、C51 的标题及数据区 | 存在整组保留和按表型切换布局的设置 | 继续检查跨页时运动员/队伍是否完整、续页表头是否正确，不只比较第一页 |

原始模板保存了 Arial 8pt、具体列坐标、行高和样式。FastReport 的对象坐标不能直接当作 PDF 点数复制；应结合母版、脚本的可见性与布局分支，以及参考 PDF 最终显示共同核对。不同目录的同名模板存在差异，仍以用户指定的参考成绩册为最终视觉标准。

**明确维持已批准范围：出发单、分轮成绩、总成绩。** GSS 的同分协议、出发检查单、其他项目表、赛事资料等条目不因此新增为本软件的独立表单。

## 3. 数据组织与轮次逻辑

### 动作申报属于具体轮次和跳次

出发单模板从 `StartList` 的动作、DD、台号字段取数，而非仅从运动员个人资料读取。菜单也存在 `Competitor->Runs (assign, Jumpcodes, Times, Scores...)`。这能确认 GSS 将选手与具体出场记录关联；仅凭这些文件还不能确认其所有临场更正限制。

现有系统的 `Declaration` 与 `Attempt` 已区分申报和实际出场，`declarations.py`、`difficulty.py` 支持动作变更匹配 DD、管理员手填 DD，`start_snapshot` 保存出发时资料。这里应保持现有方向，验收重点为：

1. 修改预赛某一跳，不串改决赛或另一跳。
2. 更新动作代码后自动匹配正确男女栏 DD；管理员可直接覆盖。
3. 动作库更新后，不追溯改变已经用于成绩的动作/DD。
4. 未出发运动员的临场变更同步到相关终端；正式历史文件仍保持原内容。

这些是针对既有需求的验收重点，不表示本次重新执行了上述用例。管理员仍不必填写修改理由。

### 表单范围和计分范围分别定义

`ae_resultlist.xml` 配置了 `UseSelectedLayer`、`UseSelectedRun`、`OnlyRunsWhichCountForCurrentRanking`；分轮表、阶段表和总表的取数条件并不相同。同一个模板文件可以对应不同的数据来源与范围。

当前 `report_center.py` 已分别构造出发、分轮和总成绩上下文，并从已公布快照取成绩。建议继续校验“报表选了哪一轮”与“成绩实际采用哪些跳”一致，不依赖报表标题猜取数范围。

### 晋级配置不能跨项目照抄

`PhaseProgressionSettings.xml` 有男女分别设置的 `SkipPerHeat`、`TakePerHeat`、`SkipOverall`、`TakeOverall` 等字段。但文件本身未限定为空中技巧；`CompFormat.csv` 的条目主要面向 BA、SS/SBS、HP/SHP。

可以借鉴“把晋级拆成明确参数”的方法，不能把其中名额及分组办法当作空中技巧规则。当前国内比赛仍以建赛时确定的轮次、各轮取分与晋级去向为准。建议在已有规则页内清楚呈现各阶段之间的关系，不新增一套并行的比赛配置入口。

## 4. 架构与现场可靠性

### 文件能证实的组件划分

可识别到 `FreestyleDomainLogic.dll`、`FreestyleCalculation.dll`、`FreestyleReports.dll`、`FreestyleWCF.dll`、`OnlineJudging.exe`、`FisXml.dll`、`FisXML3.dll`、ODF 及外部显示接口组件。它们说明软件包按业务、计算、报表、通信及外部接口组织组件；不能仅凭文件名断言它们的全部调用关系或数据一致性保证。

目录同时含 SQL Server Compact、SQLite、MySQL 依赖，不代表本场全部使用了这些数据库。当前配置引用 `.sdf`；不能据此要求现有 PostgreSQL 系统换数据库。

值得继续保持的是：计算规则集中、报表只取确定结果、终端按角色取数、OBS 回放独立运行。无需复制 Windows 桌面框架或其全部接口。

### 断线恢复比正常同步更值得借鉴

菜单配置存在：

- `Server Main A/B`；
- `sync (again) with Main A`；
- `simulate slow network and do not ping (force WCF sync errors)`；
- `Test Calculation Method`。

这确认软件有主/备角色、重新同步及相关测试入口的配置，**不证明它已实现零丢失切换，也不证明测试入口在当前版本正常运行**。

现有系统已使用岗位可见游标检查与快照刷新。可借鉴的重点是把以下情境列入隔离演练：裁判提交时断网、主机已收到而裁判未见回执、恢复后改分、裁判长与播报端分别恢复、服务重启后恢复当前出场。检查服务端最终分卡、裁判端回执、角色可见性和当前运动员是否一致；不能只检查页面是否重新打开。

## 5. 建议顺序

| 顺序 | 建议 | 范围约束 |
|---|---|---|
| 1 | 用 C51 的带动作布局校准现有出发单，并用 C73A、C74A1_T 核对其余两类表单 | 既有三类表单内调整，不新增报表类型；最终版式服从参考成绩册 |
| 2 | 对照 GSS 的“出场记录—本跳申报—采用成绩”关系，核对个人、混团、双人和不同轮次不会串数据 | 保留管理员直接更正权限及自动记录，不增加填写原因流程 |
| 3 | 补充断网、回执丢失、重新同步及主机重启情境的联测 | 在隔离赛事/数据库演练，不能直接用正在比赛的数据做破坏性测试 |
| 4 | 核实新 DD 来源，明确基础表版本与本场覆盖值 | 当前源码基础表仍为 `dd_20230623.json`，本场可编辑；不因文件夹名而替换为未经核验的“2027表” |

## 6. 本次未作出的判断

- 没有确认 GSS 的完整计分算法、动作重复算法、AES 双人同步规则或其正式适用版本；报表脚本中的枚举及标签不能替代官方规则。
- 没有运行 GSS 对比成绩、验证 GUI 工作流、测试主备切换或设备通信。
- 没有修改现有 PRD、技术栈、程序、安装版和交付包；本文件是后续调整的依据。

本次也检索了 GitHub。可确认的成熟参考为 [FastReport 开源项目](https://github.com/FastReports/FastReport)，其 [模板文档](https://fastreports.github.io/FastReport.Documentation/Report.html) 说明 FRX 模板、数据和预览输出的关系。这能辅助理解本地模板格式，不等于 GSS 自身开源，也没有理由据此替换当前 WeasyPrint 实现。
