# Ausculta — Cardiology Decision-Support Q&A

[![CI](https://github.com/PlastikBaum/ausculta/actions/workflows/ci.yml/badge.svg)](https://github.com/PlastikBaum/ausculta/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Go](https://img.shields.io/badge/Go-1.27-00ADD8?logo=go&logoColor=white)
![Node](https://img.shields.io/badge/Node-22-5FA04E?logo=nodedotjs&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)


An evidence-grounded question-answering system for cardiology: answers are retrieved from a local corpus
(NICE recommendations, Chinese and English guideline excerpts, PubMed abstracts and a cardiovascular knowledge graph)
before the model writes anything, and every claim is then checked against its cited evidence.

## Screenshots

| Chat with evidence panel | Sessions and graph paths |
|---|---|
| ![chat](reports/figures/ui_chat_evidence.png) | ![sessions](reports/figures/ui_sessions.png) |

| Evaluation metrics | Before / after Chinese guidance |
|---|---|
| ![eval](reports/figures/fig_eval_metrics.png) | ![before-after](reports/figures/fig_eval_before_after.png) |

## Features

- **Evidence-first answers** — three-way retrieval (structured recommendations / Chinese guidance / English guidance and literature) with LLM re-ranking; answers follow a fixed four-part structure: Conclusion, Evidence, Uncertainty, Clinical judgement required
- **Guideline text up front** — matched NICE recommendations are reproduced verbatim at the top of the answer, never paraphrased by the model; where Chinese and UK guidance differ, both are shown side by side
- **Citation and number checks** — every claim carries `[n]`; any figure in the answer must appear in the cited evidence; unsupported sentences are removed by a second-pass audit
- **Out-of-scope discipline** — questions outside the seven covered topics are answered explicitly as general medical knowledge, with no citations attached
- **Knowledge graph** — 2,337 nodes and 3,204 edges, with graph paths and ICD-10 / ICD-11 / SNOMED mappings
- **Sessions** — SQLite storage behind a `SessionStore` interface (swappable for MySQL), pinning, archiving, trash, search, sorting, automatic titles, summaries every six turns, incremental event fetching
- **Accounts and security** — PBKDF2 passwords, hashed tokens, device list, rate limiting, de-identification gate
- **Sharing and export** — revocable share links with view counts, read-only share page, print view and PDF export
- **Admin overview** — seven-day trend, audit trail, de-identification statistics
- **Self-healing runtime** — `scripts/doctor.ps1` plus a scheduled task that checks and restarts the service every five minutes
- **Answer cache** — content-addressed, invalidated automatically when code or corpus changes

## Architecture

| Layer | Choice |
|---|---|
| Front end | React 19 + Vite |
| Gateway | Go 1.27 + Gin (stateless; launches the engine per request) |
| Engine | Python (retrieval / re-ranking / generation / verification) |
| Storage | SQLite (WAL) |
| Model | DeepSeek API (`deepseek-flash`, `deepseek-v4-pro`) |

## Quick start

```powershell
pip install -r requirements.txt
python src/check_data.py

cd src/web/client && npm install && npm run build && cd ../../..
cd src/web/server && go build -o clinicalqa.exe . && cd ../../..

$env:DEEPSEEK_API_KEY = "sk-..."
.\scripts\launch.ps1        # self-check, start service, open browser
```

Default address `http://localhost:8090`; default accounts `admin / Admin@1234`, `doctor01 / Doctor@1234`.

## Self-hosting and administration

No public instance is provided: see docs/deploy.md for the full guide (build, corpora, environment
variables, systemd / Windows service, reverse proxy). Administrators can manage accounts either from
the admin pages or from the command line:

`powershell
python scripts/admin_cli.py login admin Admin@1234
python scripts/admin_cli.py users
python scripts/admin_cli.py create-user --id zhangws --name "Dr Zhang" --password Clinic2026
`

## Data

Raw and restricted corpora are **not distributed with this repository** — see `docs/data-license.md`.
Publicly redistributable: NICE recommendations (Open Government Licence, attribution required) and CC-BY guideline summaries.

## Evaluation and gate

```powershell
python tests\eval_quality_v2.py --gate
powershell -File scripts\test_all.ps1
```

Thresholds live in `tests/gate_thresholds.json` (answer rate 0.85, citation coverage 0.35, dosage numeric grounding 0.80, general-question answer rate 0.80).

## Layout

```
data/         raw and processed corpora, SQLite database
docs/         requirements, implementation notes, data licence, design PDF
reports/      evaluation results (JSON) and figures
scripts/      launch, doctor, test runner, figure generation
src/          engine, gateway, front-end sources
tests/        API, UI, guest, engine unit tests and evaluation
```

## Licence and disclaimer

- Code is for coursework and research; it is not a medical device.
- Output is a summary of evidence, not a diagnosis or prescription; clinical decisions remain with the treating physician.
- Cited data remain under their own licences (see `docs/data-license.md`).

---

## 中文说明

Ausculta 是一个面向医生的**证据型问答系统**：回答不是凭模型记忆生成，而是先在本地语料里检索（NICE 结构化推荐条款、中英文指南片段、PubMed 摘要、心血管知识图谱），再让模型在有引用约束下归纳，最后逐句核对引用与数值。

### 功能

- **证据化问答**：三路召回 + LLM 重排；答案固定四节（结论 / 依据 / 不确定 / 需结合临床判断）
- **指南原文要点**：命中的 NICE 推荐条款原文照录在答案最前，不经模型改写；中外指南冲突时并列呈现
- **引用与数值校验**：每个论断带 `[n]`；数字必须能在被引证据中找到；无依据句子经二次核查删除
- **域外拒答**：不属于已收录 7 个主题的问题，明确声明范围并用通用医学常识作答（不挂引用）
- **知识图谱**：2337 节点 / 3204 边，图谱路径与 ICD-10 / ICD-11 / SNOMED 编码映射
- **会话系统**：SQLite 存储（`SessionStore` 接口可换 MySQL）、置顶/归档/回收站/搜索/排序、标题自动生成、每 6 轮摘要、增量事件拉取
- **账号与安全**：PBKDF2 密码、令牌哈希存储、设备列表、每账号最多 10 个令牌、限流、脱敏确认闸门
- **分享与导出**：7 天有效分享链接（可撤销、统计访问）、只读分享页、打印视图与 PDF 导出
- **管理后台**：7 天趋势、审计记录、脱敏统计
- **运行自愈**：`scripts/doctor.ps1` + 计划任务每 5 分钟检查并重启服务
- **同问题缓存**：按内容指纹失效

### 技术栈

前端 React 19 + Vite；网关 Go 1.27 + Gin（无状态，按请求拉起引擎）；引擎 Python；存储 SQLite（WAL）；模型 DeepSeek API。

### 快速开始

```powershell
pip install -r requirements.txt
python src/check_data.py

cd src/web/client && npm install && npm run build && cd ../../..
cd src/web/server && go build -o clinicalqa.exe . && cd ../../..

$env:DEEPSEEK_API_KEY = "sk-..."
.\scripts\launch.ps1
```

### 自建部署与管理

仓库不提供公网实例；完整步骤见 docs/deploy.md（构建、语料、环境变量、systemd / Windows 服务、反向代理）。
管理员既可以在后台页面管理账号，也可以用命令行：

`powershell
python scripts/admin_cli.py login admin Admin@1234
python scripts/admin_cli.py users
python scripts/admin_cli.py create-user --id zhangws --name "张医生" --password Clinic2026
`

### 数据

原始数据与受限语料**不随仓库分发**，详见 `docs/data-license.md`。公开可再分发的部分：NICE 推荐条款（OGL，需署名）、CC-BY 指南解读。

### 评测与门禁

```powershell
python tests\eval_quality_v2.py --gate
powershell -File scripts\test_all.ps1
```

阈值在 `tests/gate_thresholds.json`（作答率 0.85 / 引用覆盖 0.35 / 剂量数值可核 0.80 / 通用作答 0.80）。

### 许可与声明

- 代码仅用于课程学习与研究，不等同于医疗器械软件。
- 系统输出为**证据整理**，不构成诊疗意见；临床决策由医生结合患者情况作出。
- 引用数据须遵守各自许可（见 `docs/data-license.md`），本项目不随库分发受限数据。
