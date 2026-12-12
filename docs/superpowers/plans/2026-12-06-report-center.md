# GSS 式成绩册 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 按已确认样表提供三类表单、真实 PDF 预览及所选整册输出。
**Architecture:** 复用现有公告、出发单和 ReportBook 冻结文件；新增报表视图与模板，不变更评分及晋级算法。旧文件 URL 和数据保持可用。
**Tech Stack:** Python、Django、WeasyPrint、pypdf；原生 HTML/CSS/JS。
**Spec:** `docs/superpowers/specs/2026-12-06-report-center-design.md`。

## Global Constraints

- 仅出发单、分轮成绩、总成绩，不添加其他表单、封面、目录或签字栏。
- PDF 按参考 A4 表样，正文真实数据，个人／混团／双人数据隔离。
- 管理员不填修改原因；预览不修改比赛数据；旧文件保持原字节。
- 只校验所选文件；当前未公布评分不进入正式输出。

## Review Focus

- 未来轮次未完成不能阻止已完成轮次独立输出。
- 多跳、并列入围、DNS/DNF/DSQ、零分不可丢失或被虚构为数值。
- 组合和队伍不能按成员名次错误混排。
- 页面边界、长单位和多页表头必须实际渲染检查。
- 同一数据重复导出不得生成重复正式版，历史 PDF 不受后续更改影响。

## Task 1: 规范及独立报表取数

Files: `docs/产品需求文档.md`、`docs/技术设计与开发文档.md`、新增 `competition/report_center.py`、`competition/test_report_center.py`。

- [x] 更新旧报表条款，与已确认范围一致。
- [x] 写失败测试：目录只含三类、同组多个轮次取数不混淆、未来轮次不阻止所选完成轮次；运行确认失败。
- [x] 实现 `catalog(round_obj)`、`document(round_obj, kind)`，复用已公布快照和既有明细计算，不更改成绩。
- [x] 通过测试。

## Task 2: 对照样表制作 PDF

Files: 新增 `templates/competition/report_document.html`、`templates/competition/parts/report_metadata.html`。

- [x] 写测试：分轮含五席与 Air/Form/LDG；总成绩按阶段且不附独立评分页；混团成员与双人席位数据正确。
- [x] 实现 `render_document(context)`，使用 WeasyPrint 的运行页眉、重复表头及页脚计数。
- [x] 用样本第8页的同一行数据渲染并对照；用多页和长单位样例检查分页。

## Task 3: 报表中心与正式输出

Files: `parts/reports.html`、`workspace.py`、`desk.html`、`urls.py`、`book.py`、新增报表 CSS/JS。

- [x] 写失败测试：单项和多项预览、正式完成守卫、旧文件不变、重复导出幂等、其他赛事 ID 拒绝。
- [x] 实现 `output(request, event_id)`，支持预览及正式保存；目录、顺序和保存位置通过管理员表单传入。
- [x] 旧整册入口转接三类表单汇编，去掉新增页内容；旧冻结文件继续读取。
- [x] 浏览器检查表单选择、预览、下载、历史、窄屏。

## Task 4: 交付

- [x] 运行相关及全套测试；核对实际 PDF，不仅检查文件头。
- [x] 更新使用手册和界面对照，安装目录部署，保留 OBS 进程。
- [x] 更新交付包并核对所改文件字节与包内一致。

用户已批准范围与样式要求，按当前会话原有方式直接实施，无额外审批轮次。当前工作区没有 Git 仓库，不创建提交。

## 执行记录

- 91 项自动化测试通过，其中成绩册专项 22 项，覆盖分轮／总表、三种赛制、原始成绩更正、模板变更、旧档案恢复和同名文件防覆盖。
- 已在隔离 PostgreSQL 的九人样例上完成原PDF数据复算及浏览器预览、顺序、正式下载、目录记忆、历史和三种屏宽检查。
- Ruling: 多跳累计、指定总分在同一运动员块显示正式轮次成绩，异常结果逐跳保留；这是现有成绩字段的正确呈现，不新增表单。
- Ruling: 文件名增加稳定内部 E 标识防止跨赛事同名覆盖，不增加建赛编号输入。
- 代码只读复核发现的混团身份、同分取跳、文件覆盖及多跳状态问题已加入失败回归后修复。

- 最后一轮实页检查修复了元数据浮动分栏跨页重复，改为成组的左右表格；另验证双人七席的最右列位于A4页边距内。两个问题均先复现失败再修复。
