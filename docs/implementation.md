# Ausculta · 实现记录

> 本文件记录当前系统已落实的内容，供撰写实验报告时取用。
> 与 `requirements.md`（需求对照）配合看：那边是对要求，这边是对实现。

## 1. 数据

| 数据 | 规模 | 位置 |
|---|---|---|
| CMeIE 三元组 | 3204 条 | `data/processed/cmeie_triples.jsonl` |
| 知识图谱 | 2337 节点 / 3204 边 / 39 种关系 | `data/processed/kg.graphml` |
| PubMed 摘要 | 500 条 | `data/processed/pubmed_cardio.jsonl` |
| 英中术语表 | 135 条 | `data/processed/term_en.json` |
| ICD-10 编码 | 76 条 | `data/processed/icd10_cardio.json` |
| ICD-11 编码 | 87 条（本机 ICD-API，release 2026-01） | `data/processed/icd11_cardio.json` |
| SNOMED 编码 | 110 条（GPS 2026-01 发布包） | `data/processed/snomed_cardio.json` |

SNOMED 发布包本体在 `data/raw/gps/`（40 MB TSV + zip），**不随交付包分发**（CC BY-ND）。

## 2. 检索与生成

| 能力 | 实现 |
|---|---|
| 文献检索 | 自实现 BM25（k1=1.5, b=0.75），英文语料分词，查询侧中→英扩展 |
| 交互图谱 | ECharts graph 力导向布局，`GET /kg/neighbors?node=&depth=&limit=` 取 ego 子图，点击节点换中心，按需动态加载（echarts 382 KB gzip 单独分包） |
| 图谱检索 | 实体最长匹配 + 意图→关系类型两段式选择，上限 14 条边 |
| 指代消解 | 规则优先（代词与属性追问词），失败再调 LLM，候选实体白名单约束 |
| 术语映射 | 三套编码：SNOMED / ICD-11 / ICD-10，按实体查表 |
| 生成 | DeepSeek chat/flash，证据编号注入，无证据显式拒绝 |
| 降级 | 无 Key 或调用失败时回退证据抽取式回答，并在 `meta.degraded` 标记 |
| 风险模型 | 调 `experiment1/src/predict_cli.py`，七项特征齐备才出分，否则返回 `missing_slots` |
| 上下文 | 6 轮窗口 + 每 6 轮生成 150 字摘要（LLM 主路、TextRank 兜底） |
| 流式 | SSE：retrieval → delta → done，done 带 latency 与 token 用量 |

## 3. 接口（共 32 条）

| 组 | 路径 |
|---|---|
| 认证 | /auth/login /auth/logout /auth/me /auth/password /auth/logout-all |
| 会话 | /sessions（GET/POST/DELETE） /sessions/claim /sessions/:id（PATCH/DELETE） /sessions/:id/events |
| 问答 | /ask /ask/stream /sessions/:id/ask /sessions/:id/ask/stream |
| 术语 | /term/lookup /snomed/lookup /icd11/search |
| 知识底座 | /kg/search /papers/search |
| 脱敏 | /deidentify/scan |
| 管理 | /users（GET/POST） /users/:id/disable /users/:id/reset-password /audit |
| 系统 | /health /stats /stats/usage /stats/deid |

## 4. 前端

页面：对话（`/`）、设置浮层、管理后台（`#/admin/overview|users|audit`）。
组件目录：AdminOverview.jsx, AdminShell.jsx, AuditPage.jsx, SettingsDialog.jsx, SettingsPage.jsx, SettingsShell.jsx, UsersPage.jsx

能力：流式渲染、引用角标联动、证据面板、轮次定位、会话搜索/重命名/删除、空会话回收、
中英切换（≈260 词条）、术语双语对照、响应式侧栏抽屉、风险评分卡片。

## 4.5 存储与安全（产品化）

| 项 | 实现 |
|---|---|
| 存储 | SQLite（`data/app.db`，WAL），`SessionStore` 接口可替换为 MySQL |
| 旧数据 | 启动时从 `data/sessions` 导入，跳过访客会话 |
| 令牌 | 只存 sha256，每账号上限 10 个 |
| 分享 | 7 天过期、访问计数、可撤销 |
| 复现 | `.gitignore` / `docs/data-licence.md` / `requirements.txt` / `scripts/setup.ps1` / `src/check_data.py` |

## 5. 安全与合规

| 项 | 实现 |
|---|---|
| 脱敏 | 正则扫描（姓名/住院号/电话/身份证）→ 422 待确认 → 掩码 → 二次扫描 409 |
| 账号 | PBKDF2-HMAC-SHA256（12 万次迭代），独立 salt；不自助注册 |
| 会话 | HttpOnly cookie，令牌落盘，30 天/8 小时，滑动续期 |
| 匿名 | 访客会话不落盘（内存），登录后 `/sessions/claim` 认领 |
| 限流 | 每用户 10 次/分钟，全局并发 2 |
| 审计 | 只追加 JSONL，记录登录、登出、提问、账号操作、导出、清空 |

## 6. 自测结果

`tests/test_e2e.py`，26 项全通过（约 4 分钟）：

- 认证 6 项：错误密码 401、登录、`/me`、登出、登出后 401、TTL 边界
- 会话 5 项：新建、列表、重命名、生效、空会话无问答事件
- 问答 5 项：引用、流式、脱敏 422、确认后成功、回答不含原手机号
- 权限 3 项：管理员列表、审计、普通账号 403
- 长对话 4 项：14 轮全成功、事件按序（user=14 assistant=14）、摘要 2 次、指代解析成功
- 并发 3 项：10 并发全有响应（200×2 / 429×8）、限流生效、耗时可控

测试过程中修复的三个缺陷：

1. `PublicUser` 缺 `disabled` 字段，管理端看不到停用状态
2. 限流返回 429 前未消费请求体，Windows 客户端出现连接重置
3. 访客会话 `Events()` 仍读磁盘，返回 500

## 7. 已知限制

| 限制 | 说明 |
|---|---|
| SNOMED 覆盖 110/140 | GPS 是患者摘要子集，缺 `Hypotension`、`ST elevation myocardial infarction` 等裸概念 |
| ICD-11 中文缺失 | 本机包为 `2026-01_en`，中文检索返回 "Not available in the requested language" |
| 摘要与统计内存态 | token 用量、脱敏分布存内存，重启清零 |
| 审计未记录问答内容 | 只记会话 ID 与字符数，不存问题原文 |
| 会话文件无归档 | 文档写 180 天，实际未实现自动归档 |

## 8. 代码结构

Python 引擎（`src/`）：build_snomed_from_gps.py, fetch_icd11.py, fetch_icd11_local.py, fetch_snomed.py, llm_client.py, memory.py, rag_engine.py, risk_caller.py
Go 服务（`src/web/server/`）：audit.go, auth.go, main.go, ratelimit.go, stats.go, store.go, usage.go

引擎以 stdin/stdout JSON 与 Go 通信，单进程一次请求，Go 侧不持有模型状态。
