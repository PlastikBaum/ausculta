# 数据来源与许可

本仓库**不包含**受版权或授权限制的原始数据，需自行获取后放入对应目录。

| 数据 | 目录 | 许可 | 能否随包分发 |
|---|---|---|---|
| CMeIE 三元组 | `data/processed/cmeie_triples.jsonl` | 依原数据集条款 | 否，需自行下载 |
| PubMed 摘要 | `data/processed/pubmed_cardio.jsonl` | 摘要版权归原作者，PubMed 条款允许研究使用 | 不随包分发 |
| SNOMED CT GPS | `data/raw/gps/` | CC BY-ND 4.0 | 否（禁止修改后分发） |
| ICD-11 | `data/processed/icd11_cardio.json` | WHO ICD-11 条款（CC BY-ND 类） | 否 |
| 指南 PDF（NHS 等） | `data/raw/guidelines/` | OGL / 各自条款 | 否 |
| CC-BY 指南解读 | `data/processed/guidelines.jsonl` | CC BY | 可分发，需保留署名 |

## 使用边界

- 本项目输出为**证据摘要**，不构成诊断或处方依据。
- 用于课程与研究时，请遵守各数据集原始许可；不得将指南 PDF 再分发。
- 若对外提供服务，需自行评估医疗数据合规（个人信息保护、等保等）。

## 复现所需

1. 按 `data/README.md` 的说明准备原始数据
2. `scripts/setup.ps1` 安装依赖并构建
3. 配置 `DEEPSEEK_API_KEY` 环境变量


## 中文指南（本地研读，不入库、不分发）

| 文件 | 处理 |
|---|---|
| 国家基层高血压防治管理指南 2020版 | 已抽取 75 段进入 guidelines_zh.jsonl；仅本地研读 |
| 中国高血压防治指南 2010 | 已抽取 237 段（乱码段已过滤）；仅本地研读 |
| 中国成人血脂异常防治指南（扫描件） | **未入库**：无文字层，Windows OCR 识别错字率约 10–15%（含数字错误），不满足医疗语料要求 |
