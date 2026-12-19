# #10 统一预警看板与人工复核闭环（江岸区公安分局）

> **SAIG 比赛订单 #10** | 发单方：江岸区公安分局 | 导师席：T01 公共安全视觉 AI | 服务端口：`8010`  
> **严格合规声明**：100% 本地离线运行 · 零人脸识别与身份信息 · 所有 AI 识别仅作“提示”进入人工复核闭环，系统绝不自动定性或自动处置。

---

## 一、核心功能与亮点

1. **#01-#09 全源统一接入标准**：
   - 提供标准 REST 接入接口 `POST /api/alerts/ingest`，统一汇聚 `#01 大客流风险`、`#02 车流/禁行区穿行`、`#03 人员跌倒`、`#04 剧烈肢体冲突`、`#05 异常聚集`、`#06 长条刀具类`、`#07 跨摄像头外观轨迹`、`#08 特殊遮面/超大包裹（默认关闭、支持开关）`、`#09 一句话抓拍检索` 共 9 类公共安全视觉提示。
   - 内置 **10 个江岸区重点摄像头点位**（巴公房子、黎黄陂路、江汉路步行街、江汉路地铁C口、汉口江滩一元广场、吉庆街、循礼门、武汉天地、咸安坊、中山大道大智路口）及 **36 条预置模拟提示**与 **36 张 Pillow 脱敏合成参考帧**（人物头部全部马赛克抽象处理，零人脸/零 PII）。
2. **地图点位 · 提示列表 · 截图复核三者联动**：
   - 内置 **100% 离线交互式 SVG 江岸区街区态势图**（零外部地图瓦片与 CDN 依赖）。
   - 点击地图点位 → 点位脉冲聚焦、列表自动筛选该点位提示、右侧即时切换脱敏截图与复核面板；点击列表任意提示 → 地图反向聚焦闪烁对应点位并同步刷新截图与审计时间线。
3. **人工复核与不可篡改审计闭环**：
   - 每条提示严格配备 **「确认提示 / 标记误报 / 标记已处置」** 三个人工操作按钮，支持填写值班员代号、处置措施（含快捷短语）与复核说明。
   - 每次状态流转均写入 SQLite `review_actions` 表并计算 **链式 SHA-256 审计哈希**，全程可追溯。
4. **自动值班日报与多格式导出**：
   - 基于 SQLite 真实数据按日期自动统计提示总量、复核率、误报率、有效处置闭环率、平均首次复核耗时、平均处置耗时、分模块（#01-#09）明细与高发点位 Top 5。
   - 支持一键生成存档，并导出 **Markdown (.md)**、**CSV (.csv, UTF-8 BOM)**、**离线单页 HTML (.html)**。
   - 可选「AI 日报润色」按需开关：**默认关闭**，代码层硬锁死仅允许 `127.0.0.1` / `localhost` 本机推理端点，未启动本机模型时自动平滑降级为离线规则模板，绝不报错、绝不上传云端。
5. **大屏指挥 + 手机端适配 + 明暗双主题**：
   - 右上角支持一键切换暗色大屏指挥主题 / 日间亮色主题（`localStorage` 记忆）。
   - 响应式布局自动适配大屏三栏与手机端四 Tab 底部导航（地图点位 / 提示列表 / 复核闭环 / 值班日报），触控按钮高度 `>= 44px`。

---

## 二、关键演示截图

| 大屏暗色指挥看板 | 地图-列表-截图三者联动 |
| :---: | :---: |
| ![大屏暗色指挥看板](docs/screenshots/01_dashboard_dark.png) | ![三者联动](docs/screenshots/02_three_way_linkage.png) |

| 人工复核闭环与 SHA 审计时间线 | 自动值班日报生成与导出 | 手机端适配与亮色主题 |
| :---: | :---: | :---: |
| ![人工复核闭环](docs/screenshots/03_review_audit_loop.png) | ![自动值班日报](docs/screenshots/04_daily_report.png) | ![手机端与亮色主题](docs/screenshots/05_mobile_light_theme.png) |

---

## 三、目录结构

```text
10/
├── backend/
│   ├── config.py           # #01-#09 提示源定义与红线合规常量
│   ├── database.py         # SQLite 多表 Schema（cameras/alerts/review_actions/daily_reports/system_settings）
│   ├── models.py           # Pydantic 请求与校验模型
│   ├── seed_data.py        # 10 点位 + 36 条模拟提示 + Pillow 脱敏参考帧生成
│   ├── report_service.py   # 值班日报实时聚合、MD/CSV/HTML 导出、127.0.0.1 离线润色降级
│   └── main.py             # FastAPI 主服务（端口 8010，CORS，静态资源与 REST API）
├── frontend/
│   ├── index.html          # 零外部 CDN 离线页面骨架
│   ├── css/style.css       # 明暗双主题变量 + 大屏三栏 + 手机端响应式样式
│   └── js/app.js           # SVG 地图三者联动、复核闭环、日报预览导出、模拟接入弹窗
├── data/
│   ├── alert_dashboard.db  # SQLite 持久化数据库
│   └── screenshots/        # 脱敏合成提示参考帧 PNG
├── tests/
│   └── test_e2e.py         # 端到端自动化验收测试（8 项全覆盖）
├── scripts/
│   └── capture_screenshots.py # Playwright 真实渲染与 5 张关键截图采集脚本
├── docs/screenshots/       # 5 张现场演示关键截图
├── start.bat               # Windows 一键启动脚本（自动打开 http://127.0.0.1:8010）
├── Dockerfile / docker-compose.yml / deploy.sh
├── requirements.txt
└── ONE_PAGE_REPORT.md      # 一页汇报说明
```

---

## 四、一键启动与部署

### 方式 1：Windows 一键启动（推荐现场演示）
双击运行根目录下的 `start.bat`（或在终端执行）：
```powershell
.\start.bat
```
脚本将自动检查依赖、初始化 SQLite 与脱敏截图、启动 FastAPI（`http://127.0.0.1:8010`）并自动打开浏览器。

### 方式 2：命令行手动运行
```powershell
python -m pip install -r requirements.txt
python -m backend.seed_data
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8010
```

### 方式 3：Docker / Linux 一键部署
```bash
bash deploy.sh
# 或直接使用 docker compose:
docker compose up -d --build
```

### 运行自动化端到端验收测试
```powershell
python tests/test_e2e.py
```

---

## 五、核心 REST API 摘要

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/health` | 健康检查与合规红线状态声明 |
| `GET` | `/api/bootstrap` | 初始化点位、#01-#09 提示源、系统开关与可用日期 |
| `GET` | `/api/cameras` | 获取 10 个点位坐标及各状态实时计数（地图联动） |
| `GET` | `/api/alerts` | 多维筛选查询提示列表（点位/模块/状态/日期/关键词） |
| `GET` | `/api/alerts/{alert_id}` | 获取单条提示详情、点位坐标、脱敏截图与审计时间线 |
| `POST` | `/api/alerts/ingest` | 统一接入 #01-#09 上游提示（自动生成脱敏参考帧） |
| `POST` | `/api/alerts/{alert_id}/review` | 提交人工复核操作（`confirmed` / `false_positive` / `resolved`）并写入 SHA 审计链 |
| `PATCH` | `/api/settings` | 切换 `#08` 模块开关或本机 `127.0.0.1` AI 润色配置（拒绝云端地址） |
| `GET` | `/api/reports/preview` | 按日期实时聚合值班日报统计 |
| `POST` | `/api/reports/generate` | 生成并存档值班日报至 SQLite |
| `GET` | `/api/reports/{report_id}/export?fmt=md\|csv\|html` | 导出 Markdown / CSV / HTML 值班日报 |

---

## 六、开源依赖、许可证与引用说明

本项目严格遵循开源合规与 100% 本地离线原则，所用核心开源组件及官方引用如下：

| 组件 | 许可证 | 官方链接 | 用途 |
| :--- | :--- | :--- | :--- |
| **FastAPI** | MIT License | https://fastapi.tiangolo.com/ | 后端 REST API 与 OpenAPI 文档框架 |
| **Uvicorn** | BSD-3-Clause | https://www.uvicorn.org/ | ASGI 高性能本地 Web 服务器 |
| **Pydantic** | MIT License | https://docs.pydantic.dev/ | 请求体校验与红线规则约束 |
| **Pillow (PIL Fork)** | HPND License | https://python-pillow.org/ | 离线生成无敏感人脸的模拟提示参考帧 |
| **HTTPX** | BSD-3-Clause | https://www.python-httpx.org/ | 本机 `127.0.0.1` 可选 AI 润色调用与测试客户端 |
| **SQLite3** | Public Domain | https://www.sqlite.org/ | 本地关系型持久化与审计台账存储 |
| **Playwright (测试用)** | Apache-2.0 | https://playwright.dev/python/ | 自动化浏览器截图与零报错巡检 |

- **数据与隐私声明**：本项目所有提示记录、摄像头点位坐标与参考截图均为本地程序合成的模拟演示数据，**不含任何真实警情数据、真实监控画面或个人生物识别/身份信息**。

---

## 工程审查合规与 AI 辅助开发声明

- **工程审查达标项**：本项目具备完整前后端代码结构（前端不直连数据库，统一经后端 API 交互）、真实 **SQLite** 本地数据持久化、**明暗主题切换**与**手机端响应式适配**，并提供一键启动脚本。
- **核心技术栈**：FastAPI + SQLite (alert_dashboard.db) + 地图/列表/截图三者联动与值班日报自动生成。
- **AI 辅助开发声明**：本项目在架构设计、前后端代码迭代、文档整理与演示样图制作过程中使用了生成式 AI（GPT 等工具）辅助开发；所有核心推理与持久化逻辑均由作者在本地真实运行验证。演示用合成图均显式标注「AI 生成」。
- **隐私与使用红线**：100% 本地离线运行，绝不上传第三方云端；**不做人脸识别、不做身份比对、不做自动定性与处置**，所有结果仅作人工复核辅助提示，禁用真实监控图片。
