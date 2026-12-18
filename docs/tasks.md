# 实验二 · 分工任务单（客户端搭建除外）

定稿 2026-11-21。覆盖指导书实验二·第一个项目（心血管临床决策辅助问答系统 RAG）的
**数据、图谱、检索、术语、LLM、管道**六个部分；**不含**前端界面搭建，也不涉及实验一
的任何开发（实验一已收尾）。

配套：`api.md`（接口契约）、`session-storage.md`（存储）、`decisions.md`（取舍与来源）。

---

## 0. 总览

| 编号 | 任务 | 依赖 | 工时 | 风险 |
|---|---|---|---|---|
| A | 数据获取与入库 | — | 4–6 h | **高**（网络/账号） |
| B | 知识图谱构建 | A（可先用假数据） | 3–4 h | 中 |
| C | BM25 检索器 | A（可先用假数据） | 2–3 h | 低 |
| D | 术语标准化 | A（可先用假数据） | 2 h | 低 |
| E | LLM 客户端（含 Mock） | — | 2–3 h | 低 |
| F | RAG Pipeline 骨架 | B/C/D/E | 3–4 h | 中 |
| G | 风险模型接入 | F | 1–2 h | 低 |

**并行策略**：A 是唯一硬依赖，但 B/C/D 可以先用 5 条假数据把代码写完，A 到位后直接换输入。
E 完全独立，建议最先做——Mock 一旦可用，F 就不被任何人阻塞。

---

## A. 数据获取与入库

**目标**：把四份数据取到本地并清洗成统一格式。

| 项 | 内容 |
|---|---|
| 输入 | CMeIE 仓库、HuggingFace、SNOMED GPS、ICD-11 账号 |
| 脚本 | `src/fetch_data.py`、`src/fetch_icd11.py` |
| 产出 | `data/raw/` 原件；`data/processed/cmeie_triples.jsonl`、`pubmed_cardio.jsonl`、`snomed_gps_cardio.tsv`、`icd11_cardio.csv` |
| 验收 | 三元组 ≥2000 条；摘要**正好 500** 条；SNOMED 心血管子集 ≥200 条；ICD-11 对照 ≥50 条 |

统一字段：

```json
// cmeie_triples.jsonl
{"subject": "高血压", "predicate": "并发症", "object": "冠心病", "source": "CMeIE"}
// pubmed_cardio.jsonl
{"id": "PMC123", "title": "...", "abstract": "...", "year": 2019}
// snomed_gps_cardio.tsv  (tab 分隔)
concept_id  preferred_term  synonym
38341003    Hypertensive disorder  hypertension
// icd11_cardio.csv
code,name,query_term
BA00,Essential hypertension,hypertension
```

**踩坑预案**：

- HuggingFace 直连不通 → 设 `HF_ENDPOINT=https://hf-mirror.com`，或用 modelscope 同名数据集
- SNOMED GPS 需注册 → 拿不到就先用公开的 SNOMED 子集替代，并在 README 注明来源
- ICD-11 OAuth → token 写 `.env`，不进仓库；拿不到 token 时脚本要能读缓存 CSV

**自检**：

```powershell
python -c "import json;print(sum(1 for _ in open('data/processed/cmeie_triples.jsonl',encoding='utf-8')))"
```

---

## B. 知识图谱构建

**目标**：三元组 → 有向图，可查询、可可视化。

| 项 | 内容 |
|---|---|
| 输入 | `data/processed/cmeie_triples.jsonl` |
| 脚本 | `src/build_kg_from_cmeie.py` |
| 产出 | `data/processed/kg.graphml`、`reports/kg_stats.json`、`docs/figures/kg.png` |
| 验收 | **节点 ≥80、边 ≥150**；关系类型分布表；PNG 可读 |

函数约定：

```python
KEYWORDS = ["高血压", "冠心病", "心力衰竭", "心肌梗死", "阿司匹林", "他汀", ...]

def load_cmeie_triples(path) -> list[dict]:
    """逐行读 JSONL，筛 subject/object 含关键词的三元组，按 (s,p,o) 去重。"""

def build_kg_from_triples(triples) -> nx.DiGraph:
    """节点=实体，边属性 relation，另存 source 便于溯源。"""

def visualize_kg(graph, out_png):
    """spring_layout，节点大小 ∝ 度中心性，中文标签用 Microsoft YaHei。"""

def export_stats(graph) -> dict:
    """返回 nodes/edges/relation_types/top_degree。"""
```

**注意**：图谱节点数不达标时，优先扩充关键词表（同义词、药物名、检查项），而不是放宽筛选阈值——后者会让图谱变成噪声。

---

## C. BM25 检索器

**目标**：给定问题，返回最相关的 3 条摘要。

| 项 | 内容 |
|---|---|
| 输入 | `data/processed/pubmed_cardio.jsonl` |
| 脚本 | `src/retriever.py` |
| 产出 | `data/processed/bm25.pkl`、`reports/retrieval_examples.md` |
| 验收 | 10 条示例查询，每条返回 top3 与分数；中英混合查询可用 |

```python
class PubMedRetriever:
    def __init__(self, corpus_path, index_path=None): ...
    def search(self, query: str, top_k: int = 3) -> list[dict]:
        """返回 [{id, title, score, snippet}]"""
```

**注意**：语料是英文，但用户问题是中文。分词要中英混合（中文 `jieba`，英文按空格与标点），
否则中文查询全部命中 0。如果召回质量差，在查询侧加一个**术语英译表**（高血压→hypertension），
比调 BM25 参数有效得多。

---

## D. 术语标准化

| 项 | 内容 |
|---|---|
| 输入 | `data/processed/snomed_gps_cardio.tsv` |
| 脚本 | `src/term_normalizer.py` |
| 产出 | 模块 + `reports/snomed_tests.md` |
| 验收 | 20 条术语能查出 concept_id；未命中返回空列表而非抛异常 |

```python
class SNOMEDNormalizer:
    def normalize(self, text: str) -> list[dict]:
        """返回 [{term, concept_id, preferred, span:[start,end]}]"""
    def lookup(self, term: str) -> dict | None: ...
```

**注意**：`normalize` 要处理英文术语与中文译名并存的情况（hypertension / 高血压），
建立一张双语别名表，后续图谱实体识别也会复用它。

---

## E. LLM 客户端（含 Mock）

| 项 | 内容 |
|---|---|
| 输入 | DeepSeek / 通义 API Key（可无） |
| 脚本 | `src/llm_client.py` |
| 产出 | 两个类 + `reports/llm_usage.md`（调用次数、token、估算费用） |
| 验收 | **无 Key 时自动用 Mock，全流程可跑**；超时 20s、重试 2 次、错误可读 |

```python
class DeepSeekClient:
    def chat(self, system: str, user: str, temperature: float = 0.2) -> dict:
        """返回 {text, model, usage:{prompt,completion}, latency_ms}"""

class MockLLMClient:
    """返回固定格式的模拟回答，内容须明确标注「模拟回答，未调用模型」。"""
```

**注意**：Mock 的输出不能伪装成真回答——里面要带 `[MOCK]` 前缀。
否则演示时容易混淆"模型真答了"和"降级了"。

---

## F. RAG Pipeline 骨架

| 项 | 内容 |
|---|---|
| 输入 | B/C/D/E 四个模块 |
| 脚本 | `src/rag_pipeline.py` |
| 产出 | `ClinicalRAG.ask()`，返回结构严格对齐 `api.md` 第 4.2 节 |
| 验收 | 用 Mock LLM 跑通；`reports/rag_examples.md` 至少 3 条示例（含无命中场景） |

```python
class ClinicalRAG:
    def __init__(self, kg_path, retriever, normalizer, llm, risk_caller=None): ...
    def extract_entities(self, query: str) -> list[dict]: ...
    def query_graph(self, entity: str, depth: int = 1) -> list[dict]: ...
    def build_prompt(self, query, graph_paths, papers, snomed) -> tuple[str, str]: ...
    def ask(self, query: str) -> dict:
        """必须返回：answer/citations/entities/graph_paths/papers/snomed/icd11/risk/meta"""
```

**硬要求**：检索为空时，`answer` 必须明确写「知识库中未检索到相关证据」，**不允许让 LLM 自由发挥**。
这是整个项目的抗幻觉底线，验收时会专门测这一条。

---

## G. 风险模型接入

| 项 | 内容 |
|---|---|
| 输入 | 实验一已部署的 `/api/predict`（已完成，无需改实验一） |
| 脚本 | `src/risk_caller.py` |
| 产出 | `RiskModelCaller` + `reports/slot_extraction_tests.md` |
| 验收 | 10 条含患者特征的问句，槽位抽取正确率 ≥8/10；无特征时 `triggered=false` |

```python
class RiskModelCaller:
    def extract_slots(self, query: str) -> dict:
        """从问句抽 {age, gender, prevalentHyp, diabetes, currentSmoker, ...}"""
    def predict(self, slots: dict) -> dict:
        """调用 /api/predict，返回 {prob, band, triggered, missing_slots}"""
```

**注意**：不是每个问题都该触发。只有抽到「年龄 + 至少一项危险因素」才调模型，
否则返回 `triggered=false` 并说明缺哪些槽位——这条规则要写进报告。

---

## H. 交接约定

1. **产物位置**：原始数据 `data/raw/`，清洗后 `data/processed/`，报告片段 `reports/`，图 `docs/figures/`
2. **不要改**：`models/`、他人的 `src/*.py`；需要改接口先提一句
3. **随机种子**：抽样统一 `random_state=42`
4. **提交粒度**：一个任务一个 commit，commit message 写「A: 数据入库，三元组 2134 条」
5. **自检先行**：交付前自己跑一遍验收命令，附输出截图或文本

---

## I. 进度表

| 任务 | 负责人 | 状态 | 备注 |
|---|---|---|---|
| A 数据获取 | | ☐ | 先确认 HF 连通性 |
| B 知识图谱 | | ☐ | 关键词表要够 |
| C BM25 检索 | | ☐ | 中文查询要测 |
| D 术语标准化 | | ☐ | 双语别名表 |
| E LLM 客户端 | | ☐ | Mock 优先 |
| F RAG 骨架 | | ☐ | 字段对齐 api.md |
| G 风险接入 | | ☐ | 槽位规则 |

---

## J. 阻塞升级

| 情况 | 处理 |
|---|---|
| HF 连不上 | 换 hf-mirror / modelscope，仍不行则用 5 条手写摘要先把管道跑通 |
| SNOMED 拿不到 | 用公开子集替代，README 注明来源与限制 |
| 无 LLM Key | 全程 Mock，不影响其他模块验收 |
| 图谱节点不足 | 扩关键词表；仍不足则在报告里如实写实际数量与原因 |
