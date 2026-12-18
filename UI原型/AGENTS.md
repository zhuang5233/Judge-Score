# Prototype Instructions

Run the local server yourself and open the preview in the browser available to this environment. Do not give the user server-start instructions when you can run it.

Before making substantial visual changes, use the Product Design plugin's `get-context` skill when the visual source is unclear or no longer matches the current goal. When the user gives durable prototype-specific design feedback, preferences, or decisions, record them in `AGENTS.md`.

When implementing from a selected generated mock, treat that image as the source of truth for layout, component anatomy, density, spacing, color, typography, visible content, and hierarchy.

Build app UI in `src/`. Keep `.openai/hosting.json`, `worker/index.js`, `scripts/prepare-sites-build.mjs`, and `tests/sites-worker.test.mjs` intact so the same local prototype can be handed to Sites. Before a Sites handoff, run `npm run build` and `npm run test:sites`; the build must leave `dist/client/index.html`, `dist/server/index.js`, and `dist/.openai/hosting.json`.

界面使用 FIS 官网参照的深蓝、白和金黄强调色。页面顶部仅保留导航和操作上下文。裁判长使用横向裁判矩阵和收分状态，仅查看与标记疑问，不设确认或复算区，播报端按参考照片采用深色双栏。仲裁名单属于报表资料，现场比赛由一名管理员操作。

赛事库管理全部比赛，本场资料与规则维护当前赛事。「本跳控制」直接列出 DNS、DNF、DSQ 等本跳状态，分卡编辑、现场记录和历史更正使用各自入口。

控制台出场队列仅显示号码、姓名及姓名右侧录像符号；动作、DD、台号和本跳操作在中央统一呈现。项目独立采集和存储录像，桌面的比赛裁判回放系统仅作交互参考。赛事归档入口统一在赛事库；设备链接和网络部署分为两个菜单，当前没有自动主备接管。

正式主机使用本场专用 OBS 全程录像与回放缓存，支持回到历史跳次从原片补取，并由主机控制裁判网页补播。保存本跳后主控和已打开回放的裁判端自动以 0.5 倍速同步回放，原视频保持原速。主控拖动进度条时，主控和裁判观看端同步预览，松手后两端停在选中画面，主动播放时沿用原倍速。

个人赛按单项组别一次设置竞赛起止时间、天气观测与执裁名单，同组预赛和决赛沿用。各轮单独设置跳数与晋级办法。

运动员管理按独立比赛和单项组别导入名单、下载模板、增删改运动员和编配号码布。逐跳申报统一从动作与出场单进入。

公网报名与动作申报原型以手机为主，一届赛事下的个人自选动作、混团和双人比赛各有入口链接。个人赛直接申报动作，混团先报名再申报，双人确认左右位后申报。混团、双人都复用赛事报名名单。联合组队保留报队单位和成员的实际单位，从报名名单选人，对方领队确认后再提交组队。双人按当前国内同单位、同性别规则演示左右正选。

公网动作申报的下拉框只显示动作代码，难度系数行只显示标签和 DD 数值。

公网原型使用紧凑的纯蓝赛事栏，在同一栏显示比赛与当前单位。手机首屏优先容纳队伍名单和申报操作，导航及主要操作的触控高度至少为 44px。

岗位专用地址和八位岗位码在设备页长期展示，误退出可直接复用，撤销或改派人员后停用旧入口。

主控申报区采用紧凑限宽布局，动作代码、DD、台号间距为 8px。全部岗位和嵌入式录像界面共用 `计分主机/competition/static/competition/fis-theme.css`，色值参照 FIS 官网当前色板，避免组件自行混用其他蓝黄配色。

裁判回放只保留外层蓝色功能条及返回评分入口，内层不再显示标题、连接状态、全屏观看或观看端说明。视频紧贴功能条铺满剩余区域，保持完整比例，不裁切比赛画面。

裁判五席收齐后仍可修改本席分数，管理员下一跳或结束本轮时公布；期间仅裁判长查看实时小分。当前交付以根目录 VERSION、PRD 与技术文档为准，原型不作为全部功能已经实现的证据。
