# 需求依据与对照

> 本文件保存实验二指导书的关键要求与实现对照。**任何功能取舍都以本文件为准**，
> 而不是凭印象或外部网页的片段。

## 1. 依据文件

| 文件 | 位置 | 说明 |
|---|---|---|
| 实验指导书-实验2.pdf | `大数据分析/_原始资料/实验指导书-实验2.pdf` | 5 页，含 ICU 备选项目 |
| 实验指导书-实验1.pdf | `大数据分析/_原始资料/实验指导书-实验1.pdf` | 2 页 |
| 本项目设计文档 | `experiment2/docs/*.md` | 自建，需与指导书一致 |

**规则**：涉及需求判断时先读 `_原始资料/` 下的原件；外部网站信息仅作补充，
且必须回填到本文件并注明来源，不得直接作为需求依据。

## 2. 指导书任务逐条对照

| # | 要求（原文摘录） | 状态 | 证据 |
|---|---|---|---|
| 1 | 从 CMeIE 提取心血管三元组，构建 NetworkX 知识图谱（**≥80 节点，150 关系**） | ✅ 超出 | 2337 节点 / 3204 关系，`data/processed/kg.graphml` |
| 1.b | `visualize_kg()` 用 spring 布局可视化，节点大小按度中心性，保存 PNG | ✅ | `docs/figures/kg.png`（139 KB） |
| 2 | PubMed 心脏摘要 **500 条**，构建 BM25 索引 | ✅ | `pubmed_cardio.jsonl` 500 条，`bm25_search()` |
| 2.b | 混合分词（英文空格 + 中文 jieba） | ⚠️ 偏离 | 环境无 jieba，查询侧改用中→英术语扩展，报告需说明 |
| 3 | 下载 SNOMED CT GPS，实现医学术语标准化映射 | ✅ **已完成** | GPS 2026-01 发布包（单 TSV 含 FSN），`src/build_snomed_from_gps.py` 匹配出 110 条 |
| 3.b | `term_normalizer.py`：SNOMEDNormalizer 类，`normalize()` / `lookup()` | ✅ | `rag_engine.py` 内 `class SNOMEDNormalizer`（`lookup()`/`normalize()`/`size`），内部转调 `snomed_for()` |
| 4 | 注册 ICD-11 API，获取心血管疾病编码对照表 | ✅ **已完成（本机部署）** | 安装 ICD-API Windows 服务（localhost:8382，release 2026-01），`src/fetch_icd11_local.py` 拉 87 条，`/icd11/search` 返回 `loaded:true` |
| 5 | 集成 DeepSeek/通义千问，实现 RAG Pipeline（`llm_client.py`，含 MockLLMClient） | ✅（Mock 以抽取式兜底替代） | `llm_client.py` + `rag_engine.py` |
| 5.b | `rag_pipeline.py`：ClinicalRAG 类，`extract_entities` / `query_graph` / `build_prompt` / `ask` | ✅ | `rag_engine.py` 内 `class ClinicalRAG`，方法名与指导书一致 |
| 6 | Web 界面：数据源统计、会话历史、可展开「检索依据」、示例问题 | ✅ | 侧栏会话列表 + `数据源`/`检索依据` 页签 |
| 7 | 调用实验一风险模型，作为额外证据源（RiskModelCaller） | ✅ | `src/risk_caller.py` → `experiment1/src/predict_cli.py` |
| 8 | 测试查询「65 岁男性，高血压合并糖尿病，近期胸痛，如何评估？」 | ✅ | 已在多轮测试中使用，返回 13 条引用 |
| 9 | 实验报告（数据质量、特征工程、模型评估、界面演示） | ❌ **未产出** | 目前只有系统设计 PDF；实验报告待写 |

## 3. 必须但未实装的项目

### 3.1 SNOMED CT GPS —— 已完成

从 `https://www.snomed.org/gps` 申请到 **GPS 2026-01 发布包**（8 MB zip，解压后是单张
40 MB TSV：`ConceptID / Active / FSN / USPreferredTerm`），无需国际版主发行。

处理流程（`src/build_snomed_from_gps.py`）：

1. 流式读 TSV，建立 英文首选词 → (conceptId, FSN, 语义标签) 索引（82 万条）
2. 用 `term_en.json` + `icd10_cardio.json` 的英文名做匹配
3. 英式/美式拼写归一（anaemia→anemia、oedema→edema、ischaemic→ischemic 等 18 组）
4. 别名表补常见异形（hypertension → hypertensive disorder、arrhythmia → cardiac arrhythmia 等 26 组）
5. 剥离 ICD 标题里的修饰词（unspecified / without complications）

结果：**110 条**中文实体 → SNOMED 编码，写入 `data/processed/snomed_cardio.json`。
接口 `/snomed/lookup` 的 `loaded` 已为 `true`，问答结果带 `snomed` 字段。

**未覆盖的 30 条**：GPS 是患者摘要子集（42.9 万概念），不含部分通用概念，
如 `Hypotension`、`ST elevation myocardial infarction`、`Unstable angina` 的裸概念；
这些实体在 ICD-11/ICD-10 侧仍有编码，不影响主链路。

**许可**：GPS 采用 CC BY-ND 4.0，允许原样使用与再分发，**禁止修改后分发**。
本项目只在本地 `data/raw/gps/` 存放发布包，交付包不含该数据文件。

### 3.2 ICD-11 编码对照（任务 4）—— 已完成

改用**本机 ICD-API**（Windows 服务，`http://localhost:8382`，release `2026-01_en`），
绕开云端 OAuth 审批：

- 服务配置 `authorizationNotRequired: true`，无需 token；请求头需 `API-Version: v2` + `Accept: application/json`
- 检索走 `/icd/release/11/2026-01/mms/search`，返回带 `theCode`（形如 `BA00.Z`）
- `src/fetch_icd11_local.py` 批量拉取，得到 87 条心血管映射
- `/icd11/search` 的 `loaded` 已为 `true`，问答结果带 `icd11` 字段

云端脚本 `src/fetch_icd11.py` 保留，供有 client id/secret 时使用。

### 3.3 实验报告（课后交付）

指导书要求包含数据质量报告、特征工程说明、模型评估结果、界面演示。
当前只有 `docs/system-design.pdf`（设计文档），**实验报告尚未撰写**。

## 4. 超出指导书的功能（C 端产品视角）

| 模块 | 内容 | 状态 |
|---|---|---|
| 入口页 | 搜索式首屏：居中输入框 + 示例问题 + 数据说明 + 匿名/登录两条路（`/?welcome=1` 可复看） | ✅ |
| 认证与会话 | Cookie 令牌、30 天/8 小时 TTL、滑动续期、登录设备列表（每账号上限 10 个） | ✅ |
| 会话管理 | 置顶、归档、回收站（软删除 + 恢复 + 永久删除）、30 天自动清理、右键菜单、批量入口 | ✅ |
| 问答体验 | 流式输出、停止生成（服务端 cancel）、Markdown 渲染、引用悬停预览、证据面板、轮次导航 | ✅ |
| 证据 | 图谱子图交互、三套编码（SNOMED/ICD-11/ICD-10）、指南语料（NHS PDF 7 份 + CC-BY 解读 23 篇，共 1543 段） | ✅ |
| 导出与分享 | 打印视图（含证据清单与免责声明）、只读分享链接（7 天过期） | ✅ |
| 个性化 | 深浅主题、对话密度、字号、界面语言（中/英）、默认模型、患者特征卡片 | ✅ |
| 管理后台 | 概览（账号/角色/待改密/停用 + 近 7 天趋势）、用户管理、审计日志（按人/动作筛选） | ✅ |
| 性能 | 事件增量拉取（`?since=`，带回退）、echarts 按需分包、静态资源哈希 | ✅ |

## 5. 自动化测试

| 套件 | 覆盖 | 结果 |
|---|---|---|
| `tests/test_e2e.py` | 认证、会话 CRUD、问答与脱敏、权限、长对话（含摘要与指代）、并发限流 | 26/26 |
| `tests/test_ui_smoke.mjs` | 登录态界面：渲染、引用、模型菜单、分享、只读页、打印视图、设置、管理概览、控制台异常 | 10/10 |
| `tests/test_guest_flow.mjs` | 访客链路：入口页 → 预填 → 发送 → 出答案 → 无异常 | 4/4 |

注意事项：三套用例共用 IP 维度限流（10 次/分钟），连续执行时访客用例需间隔 60 秒。

## 6. 仍未完成

| 项 | 说明 |
|---|---|
| 实验报告（任务 9） | 仅完成系统设计 PDF；报告待写 |
| 官方指南原文 | ESC/AHA/中文指南站点对脚本与本机均返回 403，需人工下载后放入 `data/raw/guidelines` |
| 命令面板 / 会话分支 | 未做，不在三批计划内 |

## 7. 存储与安全实现（产品化调整）

### 7.1 存储层

| 项 | 现状 |
|---|---|
| 抽象 | `SessionStore` 接口（`session_store.go`），业务只依赖接口 |
| 实现 | SQLite（`store_sqlite.go`，`data/app.db`，WAL 模式） |
| 换库 | 再写一个 `MySQLStore` 实现同一接口即可，业务代码不动 |
| 迁移 | 启动时把旧 `data/sessions/*/events.jsonl` 导入 SQLite，跳过访客会话 |
| 备份 | 拷 `data/app.db` 或用 `sqlite3 .backup` |
| 访客数据 | 只存内存，不落盘；启动时清理历史残留 |

### 7.2 安全

| 项 | 现状 |
|---|---|
| 令牌存储 | `data/tokens.json` 只存 `sha256(token)`，启动时把历史明文键迁移为哈希 |
| 设备上限 | 每账号最多 10 个有效令牌，超出淘汰最旧 |
| 分享链接 | 7 天过期、记录访问次数、支持撤销；撤销后访问返回 404 |
| 脱敏 | 正则 + 二次扫描；中文姓名仍可能漏检（已知限制） |

### 7.3 可复现性

| 文件 | 作用 |
|---|---|
| `.gitignore` | 排除运行时数据与受版权限制的原始数据 |
| `docs/data-license.md` | 各数据来源、许可、能否分发 |
| `requirements.txt` | Python 依赖 |
| `scripts/setup.ps1` | 一键装依赖、构建前端与服务 |
| `src/check_data.py` | 启动前校验关键数据文件与规模 |
| `data/README.md` | 数据目录说明与生成顺序 |

### 7.4 自动化测试

| 套件 | 覆盖 | 结果 |
|---|---|---|
| `tests/test_e2e.py` | 认证、会话 CRUD、问答脱敏、权限、长对话、并发 | 26/26 |
| `tests/test_ui_smoke.mjs` | 登录态界面：渲染、引用、菜单、分享、打印、设置、后台 | 10/10 |
| `tests/test_guest_flow.mjs` | 访客链路：空态 → 点示例 → 出答案 | 3/3 |
| `src/web/server/store_sqlite_test.go` | 存储：写入/增量读/软删除/回收站/彻底删除/归属隔离/置顶排序/访客不落库 | 5/5 |
| `tests/test_engine_units.py` | 引擎：多词术语检索、重排、引用覆盖算法、引用约束、域外通用通道 | 14/14 |
| `tests/eval_quality.py` | 30 题回答质量评测（作答率/检索命中/引用覆盖） | 见 reports/eval_baseline.json |

注意：接口/界面/访客三套用例共用 IP 维度限流（10 次/分钟），连续执行需间隔 60 秒；访客用例每次使用独立浏览器 profile。`scripts/test_all.ps1` 会按顺序跑完并自动等待限流窗口。
