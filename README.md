# Judge-Score

**一苇 YIWEI 空中技巧计分系统**，面向自由式滑雪空中技巧的场内计分、裁判协作、OBS 录像回放和公网成绩查看。

当前交付版本 **v1.13.5（2026-12-17）**，版本号见根目录 `VERSION`，交付范围及检查结果见 [交付检查](docs/交付检查.md)。

本仓库保存源码与开发文档。赛事数据库、账号密钥、录像、离线安装包以及 GSS 等第三方参考材料保留在本机，不随 Git 提交。

## 主要功能

- 个人、混合团体、双人独立建赛，共享赛事与场地资料，按国内比赛设置轮次和晋级办法。
- 在赛事中自定义组别、导入全体运动员和个人号码布。按小项添加个人选手及执裁人员，混团和双人可通过公网组队，使用独立队号和位置号。
- 管理员主控、裁判多段打分、裁判长实时查看、播报与排名晋级。
- OBS 全程录像、逐跳保存、历史补取与裁判观看端回放。
- 独立打印菜单和竞赛秘书岗位，可输出成绩公告、出发顺序、运动员确认单和 BIB 号码布分配单 PDF，以及预印证书套打。
- 赛事归档备份、长期岗位链接、公网成绩同步与观众页面。

## 目录

| 目录 | 用途 |
| --- | --- |
| `计分主机/` | 正式计分服务：Django、PostgreSQL、模板页面与浏览器交互 |
| `计分主机/public_results/` | 独立公网成绩镜像服务：接收公开快照并提供观众页面 |
| `UI原型/replay/` | 正式主机使用的 Node.js 录像、OBS 与实时画面服务 |
| `UI原型/src/` | React 界面原型与嵌入式录像界面；管理端以 Django 实现为准 |
| `云端成绩服务/` | Ubuntu 公网服务安装、Nginx 配置与更新脚本 |
| `启动器/` | macOS 启动程序的 AppleScript 源码 |
| `docs/` | PRD、技术设计、界面规范与验收记录 |
| `交付/` | 使用手册和联调说明；二进制安装包不入库 |

## 开发环境

正式源码的当前依赖固定在 `计分主机/requirements.lock` 和 `UI原型/package-lock.json`。本机验证环境为 Python 3.13、PostgreSQL 18、Node.js 26.13.1；OBS 与 MediaMTX 用于现场视频链路。

以下命令使用独立开发数据库，不连接现有比赛数据。

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r 计分主机/requirements.lock

export AE_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export PGDATABASE=judge_score_dev
# 按本机 PostgreSQL 安装情况设置 PGHOST、PGPORT、PGUSER。
createdb "$PGDATABASE"

cd 计分主机
python manage.py migrate
python manage.py createsuperuser
python venue_host.py 8473
```

管理员入口为 `http://127.0.0.1:8473/host/`；场内终端监听 `8476`，岗位入口由管理员在设备页生成。开发用 `AE_SECRET_KEY` 应在同一开发环境中保持一致，实际部署时使用独立保存的密钥。

在另一个终端构建并启动录像服务：

```bash
cd UI原型
npm ci
npm run build
node replay/host.mjs
```

录像服务监听 `127.0.0.1:8475`。实时机位还需要安装 OBS，并将对应平台的 [MediaMTX](https://github.com/bluenviron/mediamtx) 可执行文件放到 `UI原型/replay/mediamtx/mediamtx`；仓库保留配置及许可证，不包含可执行文件。本机随交付使用的 MediaMTX 版本为 `v1.21.4`。录像服务的保存目录可通过 `AE_VIDEO_PATH` 指定。

根目录的 macOS 安装与启动脚本用于配套离线交付环境，不能将仅克隆源码视为已经安装整套软件。

## 测试

计分服务测试使用 Django 创建的独立测试数据库；PostgreSQL 用户需要建库权限。

```bash
# 已配置开发环境变量，在计分主机目录执行
python manage.py test competition --noinput

# 在 UI原型目录执行
npm run test:sites
node --test tests/obs-latency.test.mjs

# 在仓库根目录执行
python 云端成绩服务/test_nginx_entry.py
python 云端成绩服务/test_nginx_routes.py
```

2026-12-12 重新解压离线运行环境，在独立数据库完成 157 项计分服务测试；另行检查云端服务及同机多岗位联动。独立裁判电脑、实体摄像机、打印机与场地网络按实际设备验收，详见验收记录。

## 文档

- [产品需求文档](docs/产品需求文档.md)
- [技术设计与开发文档](docs/技术设计与开发文档.md)
- [界面设计与功能对照](docs/界面设计与功能对照.md)
- [界面精修验收记录](docs/界面精修验收记录.md)
- [使用手册](交付/使用手册.md)
- [公网成绩服务安装说明](云端成绩服务/安装说明.md)

公网服务通过现场主机推送公开成绩快照，观众页沿用播报布局。源码中的安装脚本依赖部署包内的 `app/` 与 `wheels/`，应按安装说明准备部署包后在服务器执行。

本版完整软件包为 `交付/一苇计分系统-v1.13.5-macOS-arm64-20261217.zip`，内含云端成绩与申报服务 v1.11.0。当前仅交付 Apple 芯片 Mac 主机包；Windows／Intel Mac 主机包、自动主备切换尚未交付。历史实现计划已退役，专题验收记录保留其原始日期与测试范围。

第三方组件、字体和图标的授权说明保留在对应 `vendor/`、`mediamtx/` 等目录中。

## 公网报名与动作申报

管理员在「动作出场 → 公网申报」选择独立比赛后开放申报。每场比赛分别为参赛单位生成专用链接，可关闭比赛或撤销单位链接。个人赛按轮次与跳次申报动作。混合团体办理队伍报名和跨单位确认后申报动作。双人确认左右位后申报共同动作及两个台号。云端服务需升级至 v1.11.0。
