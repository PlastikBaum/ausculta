"""实验二 · RAG 引擎（真实图谱 + 真实摘要，LLM 仍为 Mock）。

    echo '{"question":"65 岁男性高血压如何评估"}' | python src/rag_engine.py

数据：
    data/processed/kg.graphml         CMeIE 构建的心血管知识图谱（MultiDiGraph）
    data/processed/pubmed_cardio.jsonl  Cardio_v1 前 500 条摘要
    reports/kg_stats.json             图谱统计

LLM 通道未接通，回答带 [MOCK] 前缀；实体识别、图谱路径、文献检索都是真的。
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from llm_client import DeepSeekClient
import risk_caller  # noqa: E402
from memory import build_history_block, summarize, TRIGGER_EVERY  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
KG_PATH = PROCESSED / "kg.graphml"
PAPERS_PATH = PROCESSED / "pubmed_cardio.jsonl"
STATS_PATH = ROOT / "reports" / "kg_stats.json"

MOCK_PREFIX = "[MOCK] "

# 中文术语 → 英文检索词（摘要语料是英文，不翻译就一条都命中不了）
TERM_TRANSLATION = {
    "高血压": ["hypertension", "blood pressure"],
    "糖尿病": ["diabetes"],
    "胸痛": ["chest pain"],
    "治疗": ["treatment", "therapy", "management"],
    "用药": ["medication", "drug therapy", "pharmacotherapy"],
    # 方案类问题的检索词：指南语料是英文，需要中文意图映射
    "一线": ["first-line", "first line", "initial therapy"],
    "降压药": ["antihypertensive", "blood pressure lowering"],
    "降压": ["blood pressure lowering", "antihypertensive"],
    "钙通道阻滞剂": ["calcium channel blocker", "CCB"],
    "利尿剂": ["diuretic", "thiazide"],
    "噻嗪": ["thiazide"],
    "受体阻滞剂": ["beta-blocker", "beta blocker"],
    "血管紧张素": ["angiotensin", "ACE inhibitor", "ARB"],
    "他汀": ["statin", "HMG-CoA"],
    "血脂": ["lipid", "cholesterol", "LDL"],
    "抗凝": ["anticoagulation", "anticoagulant"],
    "抗血小板": ["antiplatelet", "dual antiplatelet"],
    "剂量": ["dose", "dosage"],
    "目标值": ["target", "goal"],
    "随访": ["follow-up", "monitoring"],
    "心衰": ["heart failure"],
    "房颤": ["atrial fibrillation"],
    "药物": ["drug", "medication", "agent"],
    "剂量": ["dose", "dosage"],
    "疗程": ["duration", "course"],
    "副作用": ["adverse effect", "side effect"],
    "不良反应": ["adverse reaction", "adverse event"],
    "禁忌": ["contraindication", "contraindicated"],
    "注意": ["caution", "precaution", "safety"],
    "安全性": ["safety", "tolerability"],
    "相互作用": ["drug interaction"],
    "疗效": ["efficacy", "effectiveness"],
    "建议": ["recommendation", "guideline", "advice"],
    "诊断": ["diagnosis", "diagnostic"],
    "症状": ["symptom", "presentation"],
    "预后": ["prognosis", "outcome"],
    "危险因素": ["risk factor"],
    "预防": ["prevention", "prophylaxis"],
    "并发症": ["complication"],
    "临床表现": ["clinical manifestation", "symptom", "presentation"],
    "心肌梗死": ["myocardial infarction"],
    "心力衰竭": ["heart failure"],
    "冠心病": ["coronary"],
    "心绞痛": ["angina"],
    "心房颤动": ["atrial fibrillation"],
    "阿司匹林": ["aspirin"],
    "他汀": ["statin"],
    "吸烟": ["smoking"],
    "血脂": ["lipid", "cholesterol"],
    "卒中": ['stroke'],
    "β受体阻滞剂": ['beta blocker', 'beta-blocker'],
    "射血分数": ['ejection fraction'],
    "主动脉夹层": ['aortic dissection'],
    "肺动脉高压": ['pulmonary hypertension'],
    "康复": ['rehabilitation'],
    "难治性高血压": ['resistant hypertension'],
    "老年": ['elderly'],
    "妊娠": ['pregnancy'],
    "瓣膜": ['valve'],
    "心梗": ['myocardial infarction'],
    "体重": ['weight'],
    "容量": ['volume'],
    "肌": ['muscle'],
    "发热": ['fever'],
    "贫血": ['anemia'],
    "甲状腺": ['thyroid'],
    "痛风": ['gout'],
    "骨质疏松": ['osteoporosis'],
    "失眠": ['insomnia'],
    "疫苗": ['vaccine'],
    "腹泻": ['diarrhea'],
    "水肿": ['edema', 'fluid retention', 'congestion'],
    "监测": ['monitor', 'monitoring'],
    "检验": ['test', 'measurement'],
    "目标": ['target', 'goal'],
    "筛查": ['screening', 'screen'],
    "转诊": ['refer', 'referral'],
    "体征": ['sign'],
    "运动": ['exercise'],
    "吸氧": ['oxygen'],
    "利尿": ['diuretic'],
    "起搏": ['pacing', 'pacemaker'],
    "装置": ['device'],
    "接种": ['vaccination'],
    "肾": ['renal', 'kidney'],
    "铁": ['iron'],
}

_graph = None
_papers = None
_stats = None


def load_graph():
    global _graph
    if _graph is None and KG_PATH.exists():
        try:
            import networkx as nx

            _graph = nx.read_graphml(KG_PATH)
        except Exception:  # noqa: BLE001
            _graph = False
    return _graph or None


# ---------------- 术语双语层 ----------------
RELATION_EN = {
    "临床表现": "clinical manifestation",
    "相关（症状）": "associated symptom",
    "病因": "aetiology",
    "相关（导致）": "causal factor",
    "病理分型": "pathological subtype",
    "药物治疗": "pharmacotherapy",
    "辅助治疗": "adjunctive therapy",
    "手术治疗": "surgical treatment",
    "诊断": "diagnosis",
    "辅助检查": "diagnostic test",
    "危险因素": "risk factor",
    "预后": "prognosis",
    "并发症": "complication",
    "预防": "prevention",
    "流行病学": "epidemiology",
    "发病机制": "pathogenesis",
    "多发群体": "affected population",
    "死亡率": "mortality",
    "发病率": "incidence",
    "遗传因素": "genetic factor",
}


_TERM_EN_PATH = PROCESSED / "term_en.json"


def load_term_en() -> dict:
    """高频实体的英文名映射；缺失或损坏时返回空表，不影响主流程。"""
    try:
        return json.loads(_TERM_EN_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


# ---------------- 术语标准化数据（可选） ----------------
_SNOMED_PATH = PROCESSED / "snomed_cardio.json"
_ICD11_PATH = PROCESSED / "icd11_cardio.json"


def load_snomed() -> dict:
    """SNOMED CT GPS 心血管子集：{中文术语: {concept_id, preferred}}。缺失则返回空表。"""
    try:
        return json.loads(_SNOMED_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def load_icd11() -> dict:
    try:
        return json.loads(_ICD11_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


_ICD10_PATH = PROCESSED / "icd10_cardio.json"


def load_icd10() -> dict:
    """ICD-10 心血管编码对照（替代 SNOMED GPS）。"""
    try:
        data = json.loads(_ICD10_PATH.read_text(encoding="utf-8"))
        return data.get("terms") or {}
    except Exception:  # noqa: BLE001
        return {}


ICD10_MAP = load_icd10()


def icd10_for(term: str) -> list[dict]:
    hit = ICD10_MAP.get(term)
    if not hit:
        return []
    return [{"code": hit["code"], "title": hit.get("en", ""), "system": "ICD-10"}]


SNOMED_MAP = load_snomed()
ICD11_MAP = load_icd11()


def snomed_for(term: str) -> list[dict]:
    hit = SNOMED_MAP.get(term)
    return [hit] if hit else []


def icd11_for(term: str) -> list[dict]:
    hit = ICD11_MAP.get(term)
    return [hit] if hit else []


TERM_EN = load_term_en()


def translate(term: str) -> str:
    return TERM_EN.get(term, "")


def attach_en(result: dict) -> dict:
    """给实体与图谱路径补英文名；没有映射的条目保持原样。"""
    for ent in result.get("entities") or []:
        node = ent.get("node") or ent.get("text") or ""
        en = translate(node)
        if en:
            ent["name_en"] = en

    for path in result.get("graph_paths") or []:
        src = translate(path.get("from", ""))
        dst = translate(path.get("to", ""))
        rel = path.get("relation", "")
        if src:
            path["from_en"] = src
        if dst:
            path["to_en"] = dst
        path["relation_en"] = RELATION_EN.get(rel, "")

    return result


GUIDELINES_PATH = PROCESSED / "guidelines.jsonl"
GUIDELINES_PDF_PATH = PROCESSED / "guidelines_pdf.jsonl"
_GUIDELINE_BOOST = 1.35  # 指南权重：同等 BM25 分数下优先于摘要


def load_guidelines() -> list[dict]:
    """指南语料 = 官方指南 PDF 切段 + CC-BY 指南解读文章。"""
    out: list[dict] = []
    for path, kind in ((GUIDELINES_PDF_PATH, "guideline_pdf"), (GUIDELINES_PATH, "commentary")):
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                item["source_type"] = kind
                out.append(item)
    return out


GUIDELINES = load_guidelines()


def load_papers() -> list[dict]:
    global _papers
    if _papers is None:
        items = []
        if PAPERS_PATH.exists():
            with PAPERS_PATH.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    abstract = item.get("abstract") or ""
                    # 原文里混着 </AbstractText> 之类的标签残留，清掉再入索引
                    abstract = re.sub(r"</?[A-Za-z]+[^>]*>", " ", abstract)
                    abstract = re.sub(r"\s+", " ", abstract).strip()
                    item["abstract"] = abstract
                    items.append(item)
        _papers = items
    return _papers


def load_stats() -> dict:
    global _stats
    if _stats is None:
        try:
            _stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _stats = {}
    return _stats


# 指代词：出现这些词且本轮未识别出实体时，尝试用上一轮实体补全
PRONOUNS = ("他", "她", "它", "这", "那", "该病", "该患者", "上述", "此病", "这种", "该药",
            "后续", "还有", "接着", "继续", "下一步", "其", "两者", "它们",
            # 属性追问：省略主语，只问某个方面
            "用药", "用法", "剂量", "疗程", "副作用", "不良反应", "禁忌", "注意事项",
            "注意", "疗效", "效果", "相互作用", "联合用药", "安全性",
            # 随访与预后类追问，同样省略主语
            "预后", "复查", "随访", "筛查", "多久", "频率", "日常", "饮食", "运动",
            "生活方式", "家属", "亲属", "遗传", "目标值", "达标", "复发")


def last_entities(history: list | None) -> list[str]:
    """从历史里挑指代对象：按出现次数与图谱度数排序，取最主干的概念。

    只取最近一轮容易拿到「血压」这类泛化词；按全局频次+度数更容易落到「高血压」。
    """
    if not history:
        return []
    counts: dict[str, int] = {}
    for item in history:
        if item.get("role") != "assistant":
            continue
        for ent in item.get("entities") or []:
            counts[ent] = counts.get(ent, 0) + 1
    if not counts:
        return []

    graph = load_graph()

    def score(ent: str) -> tuple:
        deg = graph.degree(ent) if (graph is not None and ent in graph) else 0
        return (-counts[ent], -deg, -len(ent))

    return sorted(counts, key=score)


def is_english(text: str) -> bool:
    """粗判问句语言：汉字少于 2 个、且英文单词不少于 3 个 → 视为英文。"""
    han = len(re.findall(r"[\u4e00-\u9fa5]", text))
    words = len(re.findall(r"[A-Za-z]{2,}", text))
    return han < 2 and words >= 3


def entity_query_name(entity: str, english: bool) -> str:
    """英文问句优先用英文实体名；没有英文名时返回空串，避免中英混写。"""
    if not english:
        return entity
    if entity in TERM_EN:
        return TERM_EN[entity]
    for zh, ens in TERM_TRANSLATION.items():
        if zh == entity and ens:
            return ens[0]
    return ""


def rewrite_query(question: str, history: list | None) -> tuple[str, dict | None]:
    """指代消解：本轮无实体 + 含指代词 → 用上一轮实体补全检索词。

    返回 (检索用的 query, 重写说明或 None)。检索用重写后的，给模型看仍用原话。
    """
    if extract_entities(question):
        return question, None
    EN_CUES = ("it", "this", "that", "they", "them", "what about", "how about",
               "the drug", "the medication", "dosage", "dose", "side effect",
               "adverse", "contraindication", "next", "also", "more")
    lowered = question.lower()
    if not any(word in question for word in PRONOUNS) and not any(
            re.search(r"\b" + re.escape(cue) + r"s?\b", lowered) for cue in EN_CUES):
        return question, None
    entities = last_entities(history)
    if not entities:
        return question, None
    # 复数指代（它俩 / 两者 / 这两个）→ 取全部实体
    plural = ("它俩", "两者", "这两个", "二者", "它们", "俩")
    english_mode = is_english(question)
    if any(word in question for word in plural) and len(entities) > 1:
        joined = " ".join(entity_query_name(e, english_mode) for e in entities[:2])
        rewritten = f"{joined} {question}" if not english_mode else f"{question} {joined}"
        return rewritten, {"entity": "、".join(entities[:2]), "original": question,
                           "query": rewritten, "method": "rule_plural", "confidence": 1.0}
    english = is_english(question)
    name = entity_query_name(entities[0], english)
    if english:
        rewritten = f"{question} {name}".strip() if name else question
    else:
        rewritten = f"{name} {question}"
    return rewritten, {"entity": entities[0], "original": question,
                       "query": rewritten, "method": "rule", "confidence": 1.0}


REWRITE_SYSTEM = (
    "你是临床问答系统的查询改写器。只能在【候选实体】中选择一个，禁止创造新实体。"
    "输出严格的 JSON：{\"entity\": \"候选实体之一或空字符串\", \"query\": \"改写后的问题\", "
    "\"confidence\": 0 到 1 之间的小数}。若无法确定，entity 置空、confidence 置 0。"
    "改写后的 query 必须使用与【当前问题】相同的语言：问题是英文就输出英文，不要混入中文实体名。"
)


def rewrite_with_llm(question: str, candidates: list[str]) -> tuple[str, dict] | None:
    """LLM 补全：只在规则失败时调用，输出受候选实体约束。"""
    if not candidates:
        return None
    client = DeepSeekClient(timeout=120)
    if not client.available():
        return None
    user = (
        f"【候选实体】{'、'.join(candidates[:8])}\n"
        f"【当前问题】{question}\n"
        "用户的问题用了指代，请判断指的是哪个候选实体，并把问题补全成完整问句。"
    )
    try:
        result = client.chat(REWRITE_SYSTEM, user, max_tokens=120, temperature=0)
    except Exception:  # noqa: BLE001
        return None

    raw = result["text"].strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    entity = (data.get("entity") or "").strip()
    confidence = float(data.get("confidence") or 0)
    # 硬约束：实体必须在候选里，否则视为失败
    if entity not in candidates or confidence < 0.6:
        return None

    if is_english(question):
        # 英文问句：用英文实体名重拼；无英文名则只用原问句，绝不混入中文
        en_name = entity_query_name(entity, True)
        query = f"{question} {en_name}".strip() if en_name else question
    else:
        query = (data.get("query") or "").strip() or f"{entity} {question}"
        if entity not in query:
            query = f"{entity} {query}"
    return query, {"entity": entity, "original": question, "query": query,
                   "method": "llm", "confidence": round(confidence, 2)}



# 人口学、泛称类节点，出现在问句里不代表是医学实体
ENTITY_STOPLIST = {"男性", "女性", "儿童", "成人", "老年", "患者", "婴儿", "幼儿", "青少年", "年龄"}


def _build_reverse_terms() -> dict[str, str]:
    """英文术语 → 图谱中的中文节点名。优先取图谱里真实存在的节点。"""
    nodes = set(load_graph().nodes)
    mapping: dict[str, str] = {}

    # 来自 term_en.json（人工校对过的高频实体）
    for zh, en in TERM_EN.items():
        if en and zh in nodes:
            mapping[en.lower()] = zh

    # 来自 TERM_TRANSLATION（疾病名与意图词）
    for zh, ens in TERM_TRANSLATION.items():
        if zh not in nodes:
            continue
        for en in ens:
            mapping.setdefault(en.lower(), zh)
    return mapping


REVERSE_TERMS: dict[str, str] = {}


def _match_english_entities(text: str, limit: int = 5) -> list[dict]:
    """英文提问：把英文术语映射回图谱里的中文节点（长词优先）。"""
    global REVERSE_TERMS
    if not REVERSE_TERMS:
        REVERSE_TERMS = _build_reverse_terms()
    if not REVERSE_TERMS:
        return []

    lowered = text.lower()
    found: list[dict] = []
    used: set[str] = set()
    for en in sorted(REVERSE_TERMS, key=len, reverse=True):
        if len(en) < 3:
            continue
        zh = REVERSE_TERMS[en]
        if zh in used:
            continue
        if re.search(r"\b" + re.escape(en) + r"s?\b", lowered):
            used.add(zh)
            found.append({"text": en, "node": zh, "matched_by": "en_map"})
            if len(found) >= limit:
                break
    return found


def extract_entities(question: str, limit: int = 5) -> list[dict]:
    """在节点里做最长匹配；同长度时按度数排序，度数高说明是真实概念而非边角词。"""
    graph = load_graph()
    if graph is None:
        return []
    hits: list[tuple[str, int, int]] = []
    for node in graph.nodes():
        name = str(node)
        if len(name) < 2 or name in ENTITY_STOPLIST or name not in question:
            continue
        hits.append((name, len(name), graph.degree(node)))
    hits.sort(key=lambda x: (-x[1], -x[2]))
    picked: list[str] = []
    for name, _, _ in hits:
        if any(name in other for other in picked):
            continue  # 已被更长的实体覆盖
        picked.append(name)
        if len(picked) >= limit:
            break
    global REVERSE_TERMS
    if not REVERSE_TERMS:
        REVERSE_TERMS = _build_reverse_terms()

    def _has_han(text: str) -> bool:
        return any("\u4e00" <= ch <= "\u9fa5" for ch in text)

    out = []
    for name in picked:
        node = name
        matched_by = "kg_exact"
        # 图谱里存在少量英文节点（如 "heart failure"），优先映射回中文实体
        if not _has_han(name):
            zh = REVERSE_TERMS.get(name.lower())
            if zh:
                node = zh
                matched_by = "en_alias"
        out.append({"text": name, "node": node, "matched_by": matched_by})

    if not out and re.search(r"[A-Za-z]{3,}", question):
        out = _match_english_entities(question, limit=limit)
    return out


# 问题意图 → 需要优先取的关系类型
INTENT_HINTS = {
    "并发症": ["并发症", "相关（导致）", "相关（转化）"],
    "症状": ["临床表现", "相关（症状）", "治疗后症状"],
    "表现": ["临床表现", "相关（症状）", "治疗后症状"],
    "治疗": ["药物治疗", "手术治疗", "辅助治疗", "放射治疗"],
    "用药": ["药物治疗", "辅助治疗"],
    "注意": ["药物治疗", "辅助治疗", "并发症"],
    "副作用": ["药物治疗", "并发症"],
    "禁忌": ["药物治疗", "并发症"],
    "剂量": ["药物治疗"],
    "疗效": ["药物治疗", "辅助治疗"],
    "诊断": ["辅助检查", "实验室检查", "影像学检查", "内窥镜检查", "鉴别诊断", "组织学检查"],
    "检查": ["辅助检查", "实验室检查", "影像学检查", "内窥镜检查"],
    "危险因素": ["高危因素", "风险评估因素", "病因", "遗传因素"],
    "病因": ["病因", "遗传因素", "发病机制"],
    "预防": ["预防", "筛查"],
    "预后": ["预后生存率", "预后状况", "死亡率"],
    "分型": ["病理分型", "阶段"],
}


def _wanted_relations(question: str) -> list[str]:
    wanted = []
    for intent, relations in INTENT_HINTS.items():
        if intent in question:
            wanted.extend(relations)
    return wanted


def query_graph(question: str, entities: list[dict], limit: int = 14) -> list[dict]:
    """按「问句意图 + 关系多样性」挑边：每种关系最多取 2 条，命中的意图类型优先。"""
    graph = load_graph()
    if graph is None:
        return []

    wanted = _wanted_relations(question)
    candidates: list[tuple[int, str, dict]] = []  # (优先级, 方向, 边信息)

    for item in entities:
        node = item["node"]
        if node not in graph:
            continue
        for _, target, _, data in graph.out_edges(node, keys=True, data=True):
            relation = data.get("relation", "")
            score = 0
            if relation in wanted:
                score += 5
            elif wanted and any(w in relation for w in wanted):
                score += 3
            candidates.append((score, "out", {
                "from": node, "relation": relation, "to": str(target),
                "direction": "out", "source_line": data.get("source_line"),
            }))
        for source, _, _, data in graph.in_edges(node, keys=True, data=True):
            relation = data.get("relation", "")
            score = 1 if relation in wanted else 0
            candidates.append((score, "in", {
                "from": str(source), "relation": relation, "to": node,
                "direction": "in", "source_line": data.get("source_line"),
            }))

    # 优先级降序；同分时保持原顺序（稳定排序）
    candidates.sort(key=lambda item: -item[0])

    picked: list[dict] = []
    per_relation: dict[str, int] = {}
    taken: set[int] = set()

    # 第一轮：命中的意图关系优先占位（精确命中最多 5 条，部分命中 3 条）
    for idx, (score, _, edge) in enumerate(candidates):
        if score < 3:
            continue
        relation = edge["relation"]
        cap = 5 if score >= 5 else 3
        if per_relation.get(relation, 0) >= cap:
            continue
        picked.append(edge)
        per_relation[relation] = per_relation.get(relation, 0) + 1
        taken.add(idx)
        if len(picked) >= limit:
            return picked

    # 第二轮：按多样性补满（每种关系最多 2 条）
    for idx, (_, _, edge) in enumerate(candidates):
        if idx in taken:
            continue
        relation = edge["relation"]
        if per_relation.get(relation, 0) >= 2:
            continue
        picked.append(edge)
        per_relation[relation] = per_relation.get(relation, 0) + 1
        if len(picked) >= limit:
            break
    return picked



# ---------------- BM25 检索（替代词频打分） ----------------
_INDEX = {"built": False, "docs": [], "df": {}, "avgdl": 0.0, "N": 0}

TOKEN_RE = re.compile(r"[a-z][a-z\-]{2,}")


def _tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def _ensure_index() -> None:
    if _INDEX["built"]:
        return
    papers = load_papers()
    docs = []
    for paper in papers:
        text = f"{paper.get('title','')} {paper.get('abstract','')}"
        docs.append(_tokenize(text))
    df: dict[str, int] = {}
    for tokens in docs:
        for term in set(tokens):
            df[term] = df.get(term, 0) + 1
    _INDEX.update({
        "built": True, "docs": docs, "df": df,
        "avgdl": (sum(len(d) for d in docs) / len(docs)) if docs else 0.0,
        "N": len(docs),
    })


def bm25_search(question: str, top_k: int = 5, k1: float = 1.5, b: float = 0.75) -> list[dict]:
    """标准 BM25：idf × 词频饱和 × 长度归一。语料是英文，查询侧先做中→英扩展。"""
    import math

    _ensure_index()
    papers = load_papers()
    if not papers:
        return []

    terms: list[str] = []
    for zh, en_list in TERM_TRANSLATION.items():
        if zh in question:
            for en in en_list:
                # 短语拆成单词：BM25 按 token 匹配，"atrial fibrillation" 整体永远命中不了
                words = TOKEN_RE.findall(en.lower())
                terms.extend(words if words else [en.lower()])
    terms.extend(w.lower() for w in re.findall(r"[A-Za-z]{3,}", question))
    terms = list(dict.fromkeys([t for t in terms if t]))
    if not terms:
        return []

    scored = []
    for idx, tokens in enumerate(_INDEX["docs"]):
        if not tokens:
            continue
        dl = len(tokens)
        tf: dict[str, int] = {}
        for token in tokens:
            tf[token] = tf.get(token, 0) + 1
        score = 0.0
        for term in terms:
            freq = tf.get(term)
            if not freq:
                continue
            df = _INDEX["df"].get(term, 0)
            idf = math.log(1 + (_INDEX["N"] - df + 0.5) / (df + 0.5))
            score += idf * (freq * (k1 + 1)) / (freq + k1 * (1 - b + b * dl / max(_INDEX["avgdl"], 1e-6)))
        if score > 0:
            scored.append((score, idx))

    scored.sort(key=lambda kv: -kv[0])
    out = []
    for score, idx in scored[:top_k]:
        paper = papers[idx]
        out.append({
            "id": paper.get("id"),
            "title": paper.get("title"),
            "score": round(score, 2),
            "snippet": (paper.get("abstract") or "")[:320],
        })
    return out


def guideline_search(question: str, top_k: int = 3) -> list[dict]:
    """指南片段检索：与文献同一套 BM25，额外按来源加权。"""
    import math

    if not GUIDELINES:
        return []
    terms: list[str] = []
    for zh, en_list in TERM_TRANSLATION.items():
        if zh in question:
            for en in en_list:
                # 短语拆成单词：BM25 按 token 匹配，"atrial fibrillation" 整体永远命中不了
                words = TOKEN_RE.findall(en.lower())
                terms.extend(words if words else [en.lower()])
    terms.extend(w.lower() for w in re.findall(r"[A-Za-z]{3,}", question))
    terms = list(dict.fromkeys(terms))
    if not terms:
        return []

    docs = [set(_tokenize(g["text"] + " " + g.get("section", ""))) for g in GUIDELINES]
    df: dict[str, int] = {}
    for tokens in docs:
        for t in tokens:
            df[t] = df.get(t, 0) + 1
    n = len(docs)
    avg = sum(len(d) for d in docs) / max(n, 1)

    scored = []
    for i, tokens in enumerate(docs):
        score = 0.0
        dl = len(tokens) or 1
        for term in terms:
            if term not in tokens:
                continue
            idf = math.log(1 + (n - df.get(term, 0) + 0.5) / (df.get(term, 0) + 0.5))
            score += idf * (1 * 2.5) / (1 + 1.5 * (0.25 + 0.75 * dl / max(avg, 1e-6)))
        if score > 0:
            scored.append((score * _GUIDELINE_BOOST, i))

    scored.sort(key=lambda kv: -kv[0])
    out = []
    for score, i in scored[:top_k]:
        g = GUIDELINES[i]
        out.append({
            "id": g["id"],
            "source": g.get("source", "指南"),
            "section": g.get("section", ""),
            "level": g.get("level", ""),
            "title": f"{g.get('source','指南')} · {g.get('section','')}".strip(" ·"),
            "score": round(score, 2),
            "snippet": g["text"][:320],
            "type": "guideline",
        })
    return out


_CLINICAL_KEYS = ("目标", "推荐", "一线", "首选", "剂量", "mg", "禁忌", "适应证", "分级",
                  "评估", "风险", "预后", "机制", "诊断", "治疗", "随访", "证据")


def _bigrams(text: str) -> set[str]:
    text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text or "")
    if len(text) < 2:
        return {text} if text else set()
    return {text[i:i + 2] for i in range(len(text) - 1)}


def rerank(question: str, items: list[dict], top_k: int = 5) -> list[dict]:
    """按与问题的相关性重排检索结果。items 需含 title/snippet/type 等字段。"""
    if not items:
        return items
    q_grams = _bigrams(question)
    q_lower = question.lower()
    scored = []
    for rank, item in enumerate(items):
        text = " ".join(str(item.get(k, "")) for k in ("title", "snippet", "section", "abstract"))
        grams = _bigrams(text)
        overlap = len(q_grams & grams) / max(len(q_grams), 1)
        # 关键词命中
        kw = sum(1 for k in _CLINICAL_KEYS if k in question and k in text) * 0.04
        # 指南优先
        authority = {"recommendation": 0.20, "guideline": 0.10, "guideline_zh": 0.16}.get(item.get("type"), 0.0)
        # 问题要数值时，段落含数字加分
        numeric = 0.05 if re.search(r"多少|目标|几|阈值", q_lower) and re.search(r"\d", text) else 0.0
        # 原排名衰减，避免完全推翻检索
        prior = 0.25 * (1 - rank / max(len(items), 1))
        scored.append((overlap * 1.6 + kw + authority + numeric + prior, item))
    scored.sort(key=lambda x: -x[0])
    return [item for _, item in scored[:top_k]]


_RECS: list[dict] | None = None


def load_recommendations() -> list[dict]:
    """NICE 等指南的结构化推荐条目（编号、强度、证据年份）。"""
    global _RECS
    if _RECS is not None:
        return _RECS
    path = PROCESSED / "recommendations.jsonl"
    out: list[dict] = []
    if path.exists():
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    _RECS = out
    return out


TOPIC_HINTS = {
    "heart failure": ("心衰", "心力衰竭", "射血分数", "水肿", "利尿", "容量", "端坐呼吸"),
    "hypertension": ("高血压", "降压", "血压", "急症", "亚急症"),
    "atrial fibrillation": ("房颤", "心房颤动", "抗凝", "卒中预防", "CHA2DS2"),
    "stable angina": ("心绞痛", "稳定型", "胸痛", "硝酸酯"),
    "acute coronary syndrome": ("急性冠脉", "ACS", "心梗", "心肌梗死", "抗血小板", "支架"),
    "lipids": ("血脂", "他汀", "胆固醇", "LDL", "甘油三酯"),
    "chronic kidney disease": ("慢性肾", "CKD", "肾功能", "蛋白尿", "eGFR"),
}


def infer_topic(question: str) -> str | None:
    """按关键词猜问题主题；命中多个时取最长匹配。"""
    best, best_len = None, 0
    for topic, hints in TOPIC_HINTS.items():
        for hint in hints:
            if hint.lower() in question.lower() and len(hint) > best_len:
                best, best_len = topic, len(hint)
    return best


def recommendation_search(question: str, top_k: int = 3) -> list[dict]:
    """在结构化推荐条目上检索：TF-IDF 加权 + 章节标题匹配。"""
    recs = load_recommendations()
    if not recs:
        return []
    terms: list[str] = []
    for zh, en_list in TERM_TRANSLATION.items():
        if zh in question:
            for en in en_list:
                terms.extend(TOKEN_RE.findall(en.lower()) or [en.lower()])
    terms.extend(w.lower() for w in re.findall(r"[A-Za-z]{3,}", question))
    terms = list(dict.fromkeys(terms))
    if not terms:
        return []

    # 文档频率
    df: dict[str, int] = {}
    docs = []
    for rec in recs:
        text = ((rec.get("recommendation") or "") + " " + (rec.get("section") or "")).lower()
        docs.append(text)
        for t in set(terms):
            if t in text:
                df[t] = df.get(t, 0) + 1
    n = len(docs)
    idf = {t: math.log(1 + n / (df.get(t, 0) + 1)) for t in terms}

    topic = infer_topic(question)
    if not topic:
        return []          # 问题不属于任何已覆盖主题 → 不给推荐条目，避免乱引
    scored = []
    for rec, text in zip(recs, docs):
        if topic and rec.get("topic") and rec["topic"] != topic:
            continue
        body = (rec.get("recommendation") or "").lower()
        section = (rec.get("section") or "").lower()
        score = 0.0
        for t in terms:
            if t in body:
                score += idf[t]
            if t in section:
                score += idf[t] * 1.5          # 章节命中更重要
        if score <= 0:
            continue
        weight = {"strong": 1.35, "conditional": 1.15}.get(rec.get("strength"), 1.0)
        # 问「多少/目标/阈值」时，含具体数值阈值的条目加权
        if re.search(r"多少|目标|阈值|降到|控制在", question) and (
                re.search(r"\d+\s*mmhg|\d+\s*/\s*\d+|\d+\s*mg|\d+\s*%", body)
                or re.search(r"\b(reduce|below|aim|target|goal|maintain)\b", body)):
            score += 1.2


        score = score * weight / (1 + math.log(1 + len(body) / 200))
        scored.append((score, rec))
    if not scored and topic:
        for rec, text in zip(recs, docs):
            body = (rec.get("recommendation") or "").lower()
            score = sum(idf[t] for t in terms if t in body)
            if score > 0:
                scored.append((score, rec))

    scored.sort(key=lambda kv: -kv[0])
    return [
        {
            "id": f"{rec['source']}#{rec['number']}",
            "type": "recommendation",
            "title": rec["source"],
            "section": rec.get("section", ""),
            "number": rec.get("number", ""),
            "strength": rec.get("strength", "recommendation"),
            "year": rec.get("evidence_year"),
            "snippet": rec.get("recommendation", ""),
            "score": round(score, 2),
        }
        for score, rec in scored[:top_k]
    ]


RERANK_SYSTEM = (
    "你是医学检索排序器。给定一个中文临床问题和若干英文证据片段，"
    "按与问题的相关性从高到低排序。\n"
    "只输出 JSON：{\"order\": [编号,...]}，编号用片段前缀的 [n] 数字，不要解释。"
)


def llm_rerank_enabled() -> bool:
    return os.environ.get("RAG_LLM_RERANK", "1") != "0"   # 默认开启，可用 0 关闭


def llm_rerank(question: str, items: list[dict], top_k: int = 5) -> list[dict]:
    """用一次 LLM 调用给候选排序；任何异常都退回原顺序。"""
    if not items or not llm_rerank_enabled():
        return items[:top_k]
    try:
        client = DeepSeekClient(timeout=60)
        if not client.available():
            return items[:top_k]
        lines = []
        for i, item in enumerate(items[:10], 1):
            head = f"[{i}] {item.get('title', '')[:60]}"
            body = (item.get("snippet") or "")[:160].replace("\n", " ")
            lines.append(f"{head} :: {body}")
        prompt = f"问题：{question}\n\n候选：\n" + "\n".join(lines)
        result = client.chat(RERANK_SYSTEM, prompt, max_tokens=200, temperature=0.0)
        raw = re.sub(r"^```(?:json)?|```$", "", (result.get("text") or "").strip(), flags=re.M).strip()
        order = json.loads(raw).get("order") or []
        picked = [items[n - 1] for n in order if isinstance(n, int) and 1 <= n <= len(items)]
        if len(picked) < min(top_k, len(items)):
            picked += [it for it in items if it not in picked]
        return picked[:top_k]
    except Exception:  # noqa: BLE001
        return items[:top_k]


_ZH_GUIDES: list[dict] | None = None


def load_guidelines_zh() -> list[dict]:
    """中文指南语料（基层 2020 + 高血压 2010）。"""
    global _ZH_GUIDES
    if _ZH_GUIDES is not None:
        return _ZH_GUIDES
    path = PROCESSED / "guidelines_zh.jsonl"
    rows: list[dict] = []
    if path.exists():
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    _ZH_GUIDES = rows
    return rows


def _cjk_bigrams(text: str) -> set[str]:
    text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text or "")
    if len(text) < 2:
        return {text} if text else set()
    return {text[i:i + 2] for i in range(len(text) - 1)}


def guideline_zh_search(question: str, top_k: int = 3) -> list[dict]:
    """中文指南检索：问题与段落的二元组重叠。"""
    rows = load_guidelines_zh()
    if not rows:
        return []
    q = _cjk_bigrams(question)
    if not q:
        return []
    topic = infer_topic(question)
    pool = [r for r in rows if topic and r.get("topic") == topic] or rows
    scored = []
    for row in pool:
        text = (row.get("text") or "") + " " + (row.get("section") or "")
        grams = _cjk_bigrams(text)
        overlap = len(q & grams) / max(len(q), 1)
        if overlap > 0:
            scored.append((overlap, row))
    scored.sort(key=lambda kv: -kv[0])
    return [
        {
            "id": row["id"], "type": "guideline_zh", "title": row["source"],
            "section": row.get("section", ""), "year": row.get("year", ""),
            "snippet": (row.get("text") or "")[:400], "score": round(score, 3),
        }
        for score, row in scored[:top_k]
    ]


def _ensure_zh(result: list[dict], zh_pool: list[dict], top_k: int,
               question: str = "") -> list[dict]:
    """结果里若没有中文指南，但候选里有，就用最高分的中文替换末尾一条。

    仅在问题能归入已覆盖主题时才补——通用医学问题不该被塞中文指南段落。
    """
    if question and infer_topic(question) is None:
        return result
    if not zh_pool or any(item.get("type") == "guideline_zh" for item in result):
        return result
    if not result:
        return result
    return result[:-1] + [zh_pool[0]]


def retrieve(question: str, top_k: int = 5) -> list[dict]:
    """三路合并检索：结构化推荐 > 指南片段 > 文献摘要，再按相关性重排。"""
    if llm_rerank_enabled():
        # 交给 LLM 排序时先放宽召回，避免正确答案根本没进候选
        recs = recommendation_search(question, top_k=8)
        guides = guideline_search(question, top_k=4)
        zh = guideline_zh_search(question, top_k=4)
        papers = bm25_search(question, top_k=max(top_k, 8))
        picked = llm_rerank(question, recs + zh + guides + papers, top_k=top_k)
        return _ensure_zh(picked, zh, top_k, question)

    recs = recommendation_search(question, top_k=3)
    guides = guideline_search(question, top_k=3)
    zh = guideline_zh_search(question, top_k=3)
    papers = bm25_search(question, top_k=max(top_k, 8))
    picked = rerank(question, recs + zh + guides + papers, top_k=top_k)
    return _ensure_zh(picked, zh, top_k, question)


def contextual_fallback(question: str, history: list | None) -> tuple[str, dict] | None:
    """省略句兜底：本轮无实体、检索为空，但历史里有实体 → 用上一轮实体重查。"""
    entities = last_entities(history)
    if not entities:
        return None
    entity = entities[0]
    return f"{entity} {question}", {"entity": entity, "method": "contextual", "confidence": 0.8}


def extract_slots(question: str) -> dict:
    """从问句中抽取结构化槽位（年龄、性别、血压等），供风险模型使用。"""
    return risk_caller.parse_slots(question)


def build_evidence(entities, paths, papers) -> tuple[list[dict], list[str]]:
    """把证据编号化：推荐条目与指南在前，文献居中，图谱路径在后。"""
    citations: list[dict] = []
    lines: list[str] = []

    def add_rec(paper: dict) -> None:
        idx = len(citations) + 1
        strength_cn = {"strong": "强推荐", "conditional": "条件推荐"}.get(
            paper.get("strength"), "推荐")
        year = paper.get("year") or ""
        citations.append({
            "index": idx, "type": "recommendation", "title": paper["title"],
            "section": paper.get("section", ""), "number": paper.get("number", ""),
            "strength": paper.get("strength"), "year": year, "bm25": paper.get("score", 0),
            "snippet": (paper.get("snippet") or "")[:600],
        })
        snippet = (paper.get("snippet") or "").strip()
        lines.append(f"[{idx}] 【指南推荐·{strength_cn}】{paper['title']} "
                     f"{paper.get('number', '')}（证据 {year}）：{snippet}")

    def add_guide(paper: dict) -> None:
        idx = len(citations) + 1
        level = paper.get("level") or ""
        citations.append({
            "index": idx, "type": "guideline", "title": paper["title"],
            "section": paper.get("section", ""), "level": level, "bm25": paper["score"],
            "snippet": (paper.get("snippet") or "")[:600],
        })
        snippet = (paper.get("snippet") or "").strip()
        tag = f"（推荐等级 {level}）" if level else ""
        lines.append(f"[{idx}] 【指南{tag}】《{paper['title']}》：{snippet}")

    def add_paper(paper: dict) -> None:
        idx = len(citations) + 1
        citations.append({"index": idx, "type": "paper", "paper_id": paper["id"],
                          "title": paper["title"], "bm25": paper["score"],
                          "snippet": (paper.get("snippet") or "")[:600]})
        snippet = (paper.get("snippet") or "").strip()
        lines.append(f"[{idx}] 【文献摘要·非系统评价】《{paper['title']}》：{snippet}")

    for paper in papers:
        kind = paper.get("type")
        if kind == "recommendation":
            add_rec(paper)
        elif kind == "guideline":
            add_guide(paper)
        elif kind == "guideline_zh":
            idx = len(citations) + 1
            citations.append({
                "index": idx, "type": "guideline_zh", "title": paper["title"],
                "section": paper.get("section", ""), "year": paper.get("year", ""),
                "snippet": (paper.get("snippet") or "")[:600],
            })
            lines.append(f"[{idx}] 【中文指南·{paper['title']} {paper.get('year','')}】"
                         f"{paper.get('section','')}：{(paper.get('snippet') or '').strip()}")
        else:
            add_paper(paper)

    for path in paths[:8]:
        idx = len(citations) + 1
        relation = f"{path['from']} —{path['relation']}→ {path['to']}"
        citations.append({"index": idx, "type": "kg", "path": relation})
        lines.append(f"[{idx}] 【知识图谱断言】{relation}")

    return citations, lines


SYSTEM_PROMPT = (
    "你是 Ausculta（心血管临床决策辅助系统）的分析模块，服务对象是医生。任务是给出能直接用的临床分析，"
    "而不是把检索条目复述一遍。\n"
    "写作要求：\n"
    "1. 先用 1--2 句给出结论或判断，点明证据能支持到什么程度；\n"
    "2. 正文固定四节，用 `## ` 二级标题，标题字样必须完全一致："
    "`## 结论`、`## 依据`、`## 不确定`、`## 需结合临床判断`；"
    "各节长度随问题繁简调整，简单问题每节一两句即可，但四节都必须出现；\n"
    "3. 允许用医学常识解释证据之间的因果与临床取舍，但具体数值、药物、检查结论必须来自证据并标 [n]；"
    "属背景知识的用「一般而言」开头、不加编号；\n"
    "4. 证据不足时直接说明缺什么、影响哪个结论，不要每段都写「证据未涵盖」；\n"
    "5. 中文，400--600 字；段落与条目可混用；\n"
    "5b. 每条论断要写清主语与对象，不要把引用编号当主语；引用一律放在所指内容之后；\n"
    "6. 不得编造剂量、疗程或证据中没有的研究结论；\n"
    "7. 证据有来源差别：【指南推荐】优先于【指南】段落，【指南】优先于【文献摘要】，"
    "【文献摘要】优先于【知识图谱断言】；冲突时先按指南，并说明不一致之处；引用文献时用"
    "「一项研究 [n] 显示」这类限定语，不得把单篇摘要写成确定结论；图谱断言只用于说明实体关系；\n"
    "8. 涉及药物剂量、目标值、疗程的句子，若证据中没有对应数值，就写「证据未给出具体数值」，不要估算；\n"
    "9. 中外指南（如中国基层高血压指南与 NICE）对同一问题给出不同数值或阈值时，必须并列陈述"
    "（先写中国指南，再写 NICE），说明存在地区差异，不得只取一个当唯一答案。"
)

GENERAL_SYSTEM = (
    "你是 Ausculta（临床决策辅助系统）的通用医学知识模块，服务对象是医生。\n"
    "本次问题不属于本系统已收录的专科证据范围，没有检索到证据。\n"
    "本系统目前收录的主题是：高血压、心力衰竭、心房颤动、血脂异常、急性冠脉综合征、"
    "慢性肾脏病、稳定型心绞痛。\n"
    "要求：\n"
    "1. 仍然照常回答，用公认的通用医学常识作答，不要拒答；\n"
    "2. 开头必须用一句话说明：本问题不在本系统收录的主题范围内（如可判断，点名主题），"
    "以下为通用医学常识，未引用本库证据；\n"
    "3. 不标注 [n] 引用编号；结论写成医学教材层面的通行表述；\n"
    "4. 涉及具体剂量、药物选择、数值时，说明需按说明书与患者情况确定，不编造数字；\n"
    "5. 超出医学范围的问题，直接说明不在本系统服务范围；\n"
    "6. 中文，200--400 字。"
)

CITE_STRICT_SYSTEM = (
    "你是临床证据摘要的编辑。输入是一份答案草稿与证据列表。\n"
    "任务：逐句重写，使每个包含事实、数值、药物或结论的句子后面都带上对应证据编号 [n]。\n"
    "规则：1. 只允许使用给定证据里的信息；2. 证据无法支撑的句子直接删掉；"
    "3. 保留原有结构；4. 只输出重写后的正文。"
)

_NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:mg|g|ml|mmHg|mmol/L|%|次/分|周|月|年|天|小时)?")
_CLAIM_SPLIT = re.compile(r"(?<=[。；！？])")


def fast_mode() -> bool:
    """评测或低延迟场景：跳过二次引用重写，压缩证据条数。"""
    return os.environ.get("RAG_FAST", "") == "1"


def answer_temperature(default: float = 0.3) -> float:
    """评测时用 RAG_TEMPERATURE=0 固定随机性；线上默认 0.3。"""
    raw = os.environ.get("RAG_TEMPERATURE", "")
    try:
        return float(raw)
    except ValueError:
        return default


_MAX_TOKENS_OVERRIDE: int | None = None


def set_max_tokens(value) -> None:
    """由调用方（UI/脚本）指定输出上限；None 表示用默认策略。"""
    global _MAX_TOKENS_OVERRIDE
    try:
        override = int(value)
        _MAX_TOKENS_OVERRIDE = override if override >= 300 else None
    except (TypeError, ValueError):
        _MAX_TOKENS_OVERRIDE = None


def token_budget(model: str | None, default: int) -> int:
    """输出预算：优先用调用方指定值；推理型模型给更大默认。"""
    if _MAX_TOKENS_OVERRIDE:
        return _MAX_TOKENS_OVERRIDE
    if model and "pro" in model:
        return max(default, 3200)
    return max(default, 2000)


def citation_coverage(text: str) -> float:
    """含 [n] 的论断句占比（兼容「。」后置编号）。"""
    body = "\n".join(l for l in (text or "").split("\n") if not l.strip().startswith("#"))
    body = re.sub(r"([。；！？])\s*(\[\d+(?:[,\-–]\d+)*\])", r"\2\1", body)
    sentences = [s.strip() for s in re.split(r"(?<=[。；！？])", body) if len(s.strip()) >= 8]
    if not sentences:
        return 0.0
    return sum(1 for s in sentences if re.search(r"\[\d+", s)) / len(sentences)


def _tokens(text: str) -> set[str]:
    text = re.sub(r"\[[0-9,，\-–]+\]", "", text or "")
    chunks = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{3,}", text)
    grams: set[str] = set()
    for chunk in chunks:
        if chunk.isascii():
            grams.add(chunk.lower())
        else:
            grams.update(chunk[i:i + 2] for i in range(len(chunk) - 1))
    return grams


def verify_claims(answer: str, citations: list[dict]) -> dict:
    """逐条核对论断是否被所引证据支持；英文证据只做数值核对。"""
    by_index: dict[int, str] = {}
    for item in citations:
        idx = item.get("index")
        text = item.get("path") or item.get("title") or ""
        by_index[idx] = f"{text} {item.get('section') or ''}"

    body = "\n".join(l for l in (answer or "").split("\n") if not l.strip().startswith("#"))
    sentences = [s.strip() for s in _CLAIM_SPLIT.split(body) if len(s.strip()) >= 8]

    claims = supported = 0
    unsupported: list[str] = []
    numeric_issues: list[str] = []

    for sentence in sentences:
        refs = [int(n) for n in re.findall(r"\[(\d+)\]", sentence)]
        if not refs:
            continue
        claims += 1
        evidence_text = " ".join(by_index.get(r, "") for r in refs)
        if not evidence_text.strip():
            unsupported.append(sentence)
            continue
        overlap = len(_tokens(sentence) & _tokens(evidence_text)) / max(len(_tokens(sentence)), 1)
        if overlap >= 0.10:
            supported += 1
        else:
            unsupported.append(sentence)
        for num in _NUM_RE.findall(sentence):
            digits = re.sub(r"[^0-9.]", "", num)
            if digits and digits not in evidence_text:
                numeric_issues.append(f"{digits} ← {sentence[:40]}")

    all_text = " ".join(by_index.values())
    zh_ratio = len(re.findall(r"[\u4e00-\u9fff]", all_text)) / max(len(all_text), 1)
    cross_lingual = zh_ratio < 0.15
    rate = None if cross_lingual else ((supported / claims) if claims else 0.0)
    return {
        "claims": claims, "supported": supported, "cross_lingual": cross_lingual,
        "support_rate": None if rate is None else round(rate, 3),
        "unsupported": unsupported[:5], "numeric_issues": numeric_issues[:5],
    }


def enforce_citations(question: str, answer: str, evidence_lines: list[str],
                      client, model: str | None) -> str:
    """引用覆盖率过低时，要求逐句补引用；只在新答案更好时采用。"""
    if not evidence_lines or not answer:
        return answer
    before = citation_coverage(answer)
    if before >= 0.55:
        return answer
    prompt = (f"【当前问题】{question}\n\n【证据】\n" + "\n".join(evidence_lines) +
              f"\n\n【答案草稿】\n{answer}")
    try:
        result = client.chat(CITE_STRICT_SYSTEM, prompt,
                             max_tokens=token_budget(model, 900), temperature=max(0.0, answer_temperature() - 0.2))
        rewritten = (result.get("text") or "").strip()
    except Exception:  # noqa: BLE001
        return answer
    if rewritten and citation_coverage(rewritten) > before:
        return rewritten
    return answer


def is_refusal_text(text: str) -> bool:
    """开头就是拒答的答案，不插入指南要点。"""
    head = (text or "").strip()[:40]
    return any(p in head for p in ("现有证据不足", "未检索到", "无法回答"))


def guideline_preface(citations: list[dict], limit: int = 3) -> str:
    """把命中的推荐条款原样列在答案最前，作为“结论依据”。

    这段完全由证据构造，模型不参与改写——避免“指南说可以，模型写成推荐”这类漂移。
    """
    recs = [c for c in citations if c.get("type") == "recommendation"][:limit]
    if not recs:
        return ""
    strength_cn = {"strong": "强推荐", "conditional": "条件推荐"}
    lines = ["**指南原文要点**", ""]
    for c in recs:
        tag = strength_cn.get(c.get("strength"), "推荐")
        number = c.get("number") or ""
        year = c.get("year") or ""
        text = (c.get("snippet") or "").strip()
        text = " ".join(re.sub(r"\s+", " ", text).split())
        lines.append(f"> **{c.get('title', '')} {number}（{tag}，证据 {year}）**：{text}")
    zh = [c for c in citations if c.get("type") == "guideline_zh"][:1]
    if zh:
        lines.append("")
        for c in zh:
            text = " ".join(re.sub(r"\s+", " ", (c.get("snippet") or "").strip()).split())
            lines.append(f"> **{c.get('title', '')}（{c.get('year', '')}）{c.get('section', '')}**：{text}")
    has_cn_guideline = bool(zh)
    if recs and has_cn_guideline:
        lines.append("")
        lines.append("> 注：中国指南与 NICE 在部分阈值、目标值上存在差异，以上已并列列出；"
                     "临床决策以所在地区规范及患者具体情况为准。")
    lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


AUDIT_SYSTEM = (
    "你是临床证据核查员。输入是一份答案草稿与证据列表。\n"
    "任务：逐句核对草稿是否被证据支持，删掉不被支持的句子。\n"
    "规则：\n"
    "1. 只依据给定证据判断，不要用你自己的医学知识补充；\n"
    "2. 证据未提及的具体数值、剂量、疗程、研究结论所在句子，一律删除；\n"
    "3. 保留结论、结构与小标题，删句后语句要通顺；\n"
    "4. 只输出 JSON：{\"answer\": \"删减后的正文\", \"removed\": [\"被删的句子\"]}，不要其他文字。"
)


def audit_answer(answer: str, evidence_lines: list[str], client, model: str | None):
    """二次核查：返回 (清洗后的答案, 被删句子列表)。失败时原样返回。"""
    if not answer or not evidence_lines:
        return answer, []
    prompt = ("【证据】\n" + "\n".join(evidence_lines) +
              "\n\n【答案草稿】\n" + answer)
    try:
        result = client.chat(AUDIT_SYSTEM, prompt,
                             max_tokens=token_budget(model, 1200), temperature=0.0)
        raw = (result.get("text") or "").strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
        data = json.loads(raw)
        cleaned = (data.get("answer") or "").strip()
        removed = data.get("removed") or []
        if cleaned and len(cleaned) >= 10:
            return cleaned, [str(x)[:120] for x in removed][:10]
    except Exception:  # noqa: BLE001
        pass
    return answer, []


def strip_unsupported_numbers(answer: str, citations: list[dict]):
    """删掉含“证据里找不到的数字”的句子；返回 (新答案, 被删句子列表)。

    与 verify_claims 的数值核对同源：数字必须出现在被引证据原文中。
    """
    blob = " ".join(
        (c.get("snippet") or "") + " " + (c.get("path") or "") for c in citations
    )
    if not blob.strip():
        return answer, []
    kept, removed = [], []
    for sentence in _CLAIM_SPLIT.split(answer or ""):
        plain = re.sub(r"\[\d+\]", "", sentence)          # 引用角标不算数字
        nums = re.findall(r"\d+(?:\.\d+)?", plain)
        if nums and any(n not in blob for n in nums):
            removed.append(sentence.strip()[:120])
            continue
        kept.append(sentence)
    if not removed:
        return answer, []
    new_answer = "".join(kept).strip()
    return (new_answer, removed) if len(new_answer) >= 10 else (answer, [])


_SECTIONS = ("结论", "依据", "不确定", "需结合临床判断")
_SECTION_FALLBACK = {
    "结论": "现有证据不足以给出明确结论。",
    "依据": "见上文列出的指南要点与引用证据。",
    "不确定": "现有证据未覆盖的部分已在上文标出，其余需结合临床判断。",
    "需结合临床判断": "具体方案应由医生结合患者具体情况与当地诊疗规范确定。",
}


def ensure_structure(answer: str) -> tuple[str, dict]:
    """检查四节是否齐全；缺哪节就补哪节（不重写已有内容）。"""
    text = answer or ""
    present, missing = [], []
    for name in _SECTIONS:
        if re.search(rf"^\s*(?:#+\s*|\*\*\s*)?{re.escape(name)}", text, flags=re.M):
            present.append(name)
        else:
            missing.append(name)
    if not missing:
        return text, {"present": present, "missing": []}

    appended, still_missing = [], []
    for name in missing:
        if name == "结论" and present:
            still_missing.append(name)      # 已有正文但缺“结论”标题：不硬塞，避免把“依据”当结论
            continue
        appended.append(name)

    if appended:
        extra = [f"## {name}\n{_SECTION_FALLBACK[name]}" for name in appended]
        text = text.rstrip() + "\n\n" + "\n\n".join(extra)
    return text, {"present": present + appended, "missing": still_missing}


def extractive_answer(question: str, citations: list[dict], papers: list[dict],
                      paths: list[dict]) -> str:
    """无 LLM 时的兜底：抽取证据原句；英文证据要标明未翻译。"""
    parts = []
    for i, paper in enumerate(papers[:2]):
        snippet = (paper.get("snippet") or "").strip()
        if not snippet:
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.。])\s+", snippet) if len(s.strip()) > 20]
        parts.append(f"{sentences[0] if sentences else snippet} [{i + 1}]")
    if paths:
        link = f"{paths[0]['from']}与{paths[0]['to']}存在「{paths[0]['relation']}」关系"
        parts.append(f"{link} [{len(papers) + 1}]")
    if not parts:
        return "现有证据不足以回答该问题。"
    english = [p for p in papers[:2] if not re.search(r"[\u4e00-\u9fff]", p.get("snippet") or "")]
    if english and len(english) == len(papers[:2]):
        return "【模型不可用，以下为证据原文摘录，未翻译、未归纳】\n" + "；".join(parts) + "。"
    return "根据检索到的证据：" + "；".join(parts) + "。（当前未接入大模型，以上为证据原句抽取。）"


def general_answer(question: str, history=None, summary=None, model=None):
    """无专科证据时：按通用医学常识回答。返回 (answer, degrade_reason)。"""
    try:
        client = DeepSeekClient(model, timeout=120) if model else DeepSeekClient(timeout=120)
    except Exception:  # noqa: BLE001
        return ("该问题不属于本系统心血管专科证据范围，且当前未配置大模型，无法给出通用回答。",
                "无证据且无 LLM，未作答")
    if not client.available():
        return ("该问题不属于本系统心血管专科证据范围，且当前未配置大模型，无法给出通用回答。",
                "无证据且无 LLM，未作答")
    prompt = build_history_block(history or [], summary) + f"【当前问题】{question}"
    try:
        result = client.chat(GENERAL_SYSTEM, prompt,
                             max_tokens=token_budget(model, 700), temperature=answer_temperature())
        text = (result.get("text") or "").strip()
        if text:
            return text, "非心血管专科问题，按通用医学常识作答（未引用本库证据）"
    except Exception:  # noqa: BLE001
        pass
    return ("该问题不属于本系统心血管专科证据范围，通用常识回答暂时不可用。", "通用通道调用失败")


CARDIO_TERMS = ("高血压", "血压", "心衰", "心力衰竭", "房颤", "心房颤动", "冠心病", "冠脉",
                "心肌", "心梗", "心绞痛", "他汀", "抗凝", "抗血小板", "瓣膜", "主动脉",
                "肺动脉", "射血分数", "支架", "PCI", "卒中", "血脂", "利尿", "β受体",
                "ACEI", "ARB", "CCB", "心电图", "超声心动")
GENERIC_ENTITIES = {"药物", "患者", "治疗", "疾病", "症状", "诊断", "检查", "风险", "临床", "研究"}


def _out_of_scope(question: str, entities: list[dict], evidence_lines: list[str]) -> bool:
    """不属于已收录主题（7 类）或没有证据 → 走通用通道并声明范围。"""
    if not evidence_lines:
        return True
    return infer_topic(question) is None


def make_title(text: str, model: str | None = None) -> str:
    """用首问生成会话标题；失败时截断原文。"""
    text = (text or "").strip()
    if not text:
        return "新对话"
    try:
        client = DeepSeekClient(model, timeout=20) if model else DeepSeekClient(timeout=20)
        if client.available():
            result = client.chat(TITLE_SYSTEM, text[:600], max_tokens=40, temperature=0.2)
            title = (result.get("text") or "").strip().strip("「」\"'")
            if title:
                return title[:24]
    except Exception:  # noqa: BLE001
        pass
    return re.sub(r"\s+", " ", text)[:20]


TITLE_SYSTEM = "为下面这段临床提问生成不超过 12 个字的会话标题，只输出标题本身，不要标点。"


def _collect(question: str, history: list | None, summary: str | None):
    """检索编排：改写 → 实体 → 图谱路径 → 三路检索 → 证据编号。"""
    query, rewrite_info = rewrite_query(question, history or [])
    entities = extract_entities(query)
    paths = query_graph(query, entities)
    papers = retrieve(query, top_k=3 if fast_mode() else 5)
    citations, evidence_lines = build_evidence(entities, paths, papers)
    return {
        "query": query, "rewrite_info": rewrite_info, "entities": entities,
        "paths": paths, "papers": papers, "citations": citations,
        "evidence_lines": evidence_lines,
    }


def _enrich(base: dict, answer: str, model: str | None, degraded: bool,
            degrade_reason: str | None, usage: dict | None) -> dict:
    entities = base["entities"]
    return {
        "answer": answer,
        "citations": base["citations"],
        "entities": entities,
        "graph_paths": base["paths"][:10],
        "papers": base["papers"],
        "snomed": [m for e in entities for m in snomed_for(e["node"])],
        "icd10": [m for e in entities for m in icd10_for(e["node"])],
        "icd11": [m for e in entities for m in icd11_for(e["node"])],
        "risk": risk_caller.predict(question_of(base)),
        "query": base["query"],
        "rewrite": base["rewrite_info"],
        "degraded": degraded,
        "degrade_reason": degrade_reason,
        "usage": usage,
        "model": model,
        "meta": {
            "model_version": model or "",
            "degraded": degraded,
            "degrade_reason": degrade_reason,
            "rewritten_query": (base["rewrite_info"] or {}).get("query") if base["rewrite_info"] else None,
            "usage": usage,
        },
    }


_LAST_QUESTION = [""]


def question_of(base: dict) -> str:
    return _LAST_QUESTION[0]


_CACHE_DIR = ROOT / "data" / "cache"


def cache_enabled() -> bool:
    return os.environ.get("RAG_CACHE", "1") != "0"


def _fingerprint() -> str:
    """引擎与语料的指纹：任一变化，缓存失效。"""
    import hashlib
    parts = []
    for p in (Path(__file__), PROCESSED / "recommendations.jsonl",
              PROCESSED / "guidelines_zh.jsonl", PROCESSED / "pubmed_cardio.jsonl"):
        try:
            st = p.stat()
            parts.append(f"{p.name}:{st.st_size}:{int(st.st_mtime)}")
        except OSError:
            parts.append(f"{p.name}:missing")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _cache_key(question: str, model: str | None, history: list | None, summary: str | None) -> str:
    import hashlib
    tail = []
    for ev in (history or [])[-2:]:
        if isinstance(ev, dict):
            tail.append(str(ev.get("text") or ev.get("content") or "")[:200])
    raw = "|".join([question.strip(), model or "", summary or "", "~".join(tail), _fingerprint()])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cache_get(key: str):
    path = _CACHE_DIR / f"{key}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def cache_put(key: str, payload: dict) -> None:
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (_CACHE_DIR / f"{key}.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

def ask(question: str, history: list | None = None, summary: str | None = None,
        model: str | None = None) -> dict:
    """非流式问答。"""
    _LAST_QUESTION[0] = question
    key = _cache_key(question, model, history, summary) if cache_enabled() else None
    if key:
        hit = cache_get(key)
        if hit:
            hit.setdefault("meta", {})["cache_hit"] = True
            return hit
    base = _collect(question, history, summary)
    evidence_lines = base["evidence_lines"]
    degraded = False
    degrade_reason = None
    usage = None
    verification = None

    if _out_of_scope(question, base["entities"], evidence_lines):
        answer, reason = general_answer(question, history, summary, model)
        degrade_reason = reason
        base["citations"], base["papers"], base["paths"] = [], [], []
    else:
        try:
            client = DeepSeekClient(model, timeout=120) if model else DeepSeekClient(timeout=120)
        except Exception:  # noqa: BLE001
            client = None
        if client is not None and client.available():
            prompt = (build_history_block(history or [], summary) +
                      f"【当前问题】{question}\n\n【证据】\n" + "\n".join(evidence_lines) +
                      "\n\n请依据以上证据回答，并在每条论断后标注 [编号]。")
            try:
                result = client.chat(SYSTEM_PROMPT, prompt,
                                     max_tokens=token_budget(model, 900), temperature=answer_temperature())
                answer = result.get("text") or ""
                usage = result.get("usage")
                if not answer.strip():
                    # 推理 token 吃掉预算 → 用双倍预算重试一次
                    retry = client.chat(SYSTEM_PROMPT, prompt,
                                        max_tokens=token_budget(model, 900) * 2, temperature=0.1)
                    answer = (retry.get("text") or "").strip()
                    usage = retry.get("usage") or usage
                if not answer.strip():
                    answer = extractive_answer(question, base["citations"], base["papers"], base["paths"])
                    degrade_reason = "模型输出为空，已回退抽取式"
            except Exception as exc:  # noqa: BLE001
                answer = extractive_answer(question, base["citations"], base["papers"], base["paths"])
                degraded = True
                degrade_reason = f"LLM 调用失败，已回退抽取式：{type(exc).__name__}"
            else:
                if not fast_mode():
                    answer = enforce_citations(question, answer, evidence_lines, client, model)
        else:
            answer = extractive_answer(question, base["citations"], base["papers"], base["paths"])
            degraded = True
            degrade_reason = "未配置 LLM Key，使用证据抽取式回答"

    if base["citations"]:
        verification = verify_claims(answer, base["citations"])
        if (verification.get("support_rate") is not None
                and verification["claims"] >= 3 and verification["support_rate"] < 0.5):
            answer = "（以下内容证据支撑有限，请结合患者具体情况判断）\n" + answer
            verification["downgraded"] = True

    audit_removed: list[str] = []
    if not fast_mode() and not degraded and base["evidence_lines"]:
        try:
            client2 = DeepSeekClient(model, timeout=120) if model else DeepSeekClient(timeout=120)
            if client2.available():
                answer, audit_removed = audit_answer(answer, base["evidence_lines"], client2, model)
        except Exception:  # noqa: BLE001
            pass

    numeric_removed: list[str] = []
    if base["citations"] and not degraded:
        answer, numeric_removed = strip_unsupported_numbers(answer, base["citations"])

    structure = None
    if base["citations"] and not degraded:
        answer, structure = ensure_structure(answer)

    preface = guideline_preface(base["citations"])
    if preface and not is_refusal_text(answer):
        answer = preface + answer

    if verification is None:
        verification = {}
    verification["audit_removed"] = audit_removed
    verification["numeric_removed"] = numeric_removed
    verification["structure"] = structure

    out = _enrich(base, answer, model, degraded, degrade_reason, usage)
    out["verification"] = verification
    if key:
        out.setdefault("meta", {})["cache_hit"] = False
        cache_put(key, out)
    return out


def ask_stream(question: str, history: list | None = None, summary: str | None = None,
               model: str | None = None):
    """流式问答：先发 retrieval，再逐条 delta，最后 done。"""
    _LAST_QUESTION[0] = question
    key = _cache_key(question, model, history, summary) if cache_enabled() else None
    if key:
        hit = cache_get(key)
        if hit:
            hit.setdefault("meta", {})["cache_hit"] = True
            yield {
                "type": "retrieval",
                "entities": hit.get("entities", []),
                "graph_paths": (hit.get("graph_paths") or [])[:10],
                "citations": hit.get("citations", []),
                "papers": hit.get("papers", []),
            }
            for chunk in re.findall(r".{1,40}", hit.get("answer") or "", re.S):
                yield {"type": "delta", "text": chunk}
            yield {"type": "done", **hit}
            return

    base = _collect(question, history, summary)
    yield {
        "type": "retrieval",
        "entities": base["entities"],
        "graph_paths": base["paths"][:10],
        "citations": base["citations"],
        "papers": base["papers"],
    }

    evidence_lines = base["evidence_lines"]
    if _out_of_scope(question, base["entities"], evidence_lines):
        answer, reason = general_answer(question, history, summary, model)
        base["citations"], base["papers"], base["paths"] = [], [], []
        for chunk in re.findall(r".{1,40}", answer, re.S):
            yield {"type": "delta", "text": chunk}
        done = _enrich(base, answer, model, False, reason, None)
        done["verification"] = None
        yield {"type": "done", **done}
        return

    try:
        client = DeepSeekClient(model, timeout=120) if model else DeepSeekClient(timeout=120)
    except Exception:  # noqa: BLE001
        client = None

    text_parts: list[str] = []
    degraded = False
    degrade_reason = None
    usage = None

    if client is not None and client.available():
        prompt = (build_history_block(history or [], summary) +
                  f"【当前问题】{question}\n\n【证据】\n" + "\n".join(evidence_lines) +
                  "\n\n请依据以上证据回答，并在每条论断后标注 [编号]。")
        try:
            for chunk in client.chat_stream(SYSTEM_PROMPT, prompt,
                                            max_tokens=token_budget(model, 900), temperature=answer_temperature()):
                if isinstance(chunk, dict):
                    if chunk.get("usage"):
                        usage = chunk["usage"]
                    piece = chunk.get("text") or ""
                else:
                    piece = str(chunk)
                if piece:
                    text_parts.append(piece)
                    yield {"type": "delta", "text": piece}
        except Exception as exc:  # noqa: BLE001
            degraded = True
            degrade_reason = f"LLM 流式失败：{type(exc).__name__}"

    answer = "".join(text_parts)
    if not answer.strip():
        answer = extractive_answer(question, base["citations"], base["papers"], base["paths"])
        degraded = True
        degrade_reason = degrade_reason or "模型未返回内容，已回退抽取式"
        yield {"type": "delta", "text": answer}

    verification = verify_claims(answer, base["citations"]) if base["citations"] else None
    done = _enrich(base, answer, model, degraded, degrade_reason, usage)
    done["verification"] = verification
    if key:
        done.setdefault("meta", {})["cache_hit"] = False
        cache_put(key, done)
    yield {"type": "done", **done}


# ---------------- 任务分发（供 Go 侧 callEngine 调用） ----------------

def task_kg_search(query: str, limit: int = 20) -> dict:
    graph = load_graph()
    hits = [n for n in graph.nodes if query.lower() in str(n).lower()][:limit]
    nodes = [{"id": n, "label": n, "group": graph.nodes[n].get("type", "entity")} for n in hits]
    edges = []
    for u, v, data in graph.edges(data=True):
        if u in hits or v in hits:
            edges.append({"source": u, "target": v, "label": data.get("relation", "")})
            if len(edges) >= limit * 2:
                break
    return {"nodes": nodes, "edges": edges, "total": len(hits)}


def task_kg_neighbors(node: str, depth: int = 1, limit: int = 60) -> dict:
    graph = load_graph()
    if node not in graph:
        return {"nodes": [], "edges": [], "total": 0, "truncated": False}
    seen = {node}
    frontier = {node}
    edges = []
    seen_edges = set()
    total_neighbors = len(set(graph.successors(node)) | set(graph.predecessors(node))) + 1
    for _ in range(max(1, depth)):
        nxt = set()
        for u in frontier:
            candidates = []
            for _, v, data in graph.out_edges(u, data=True):
                candidates.append((u, v, data.get("relation", ""), v))
            for u2, _, data in graph.in_edges(u, data=True):
                candidates.append((u2, u, data.get("relation", ""), u2))
            # 优先保留度数更高、临床关联更核心的邻居
            candidates.sort(key=lambda item: (-graph.degree(item[3]), item[3], item[2]))
            for src, dst, rel, nbr in candidates:
                if nbr not in seen and len(seen) >= limit:
                    continue
                key = (src, dst, rel)
                if key not in seen_edges:
                    seen_edges.add(key)
                    edges.append({"source": src, "target": dst, "label": rel})
                if nbr not in seen:
                    seen.add(nbr)
                    nxt.add(nbr)
        frontier = nxt
    nodes = [
        {
            "id": n,
            "label": n,
            "group": graph.nodes[n].get("type", "entity"),
            "category": "center" if n == node else "neighbor",
            "degree": int(graph.degree(n)),
            "name_en": TERM_EN.get(n, ""),
        }
        for n in seen
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "total": total_neighbors,
        "truncated": total_neighbors > len(nodes),
    }


def task_papers_search(query: str, top_k: int = 10) -> dict:
    return {"items": bm25_search(query, top_k=top_k)}


def task_snomed_lookup(term: str) -> dict:
    return {"matches": snomed_for(term)}


def task_term_lookup(term: str) -> dict:
    out = []
    if term in TERM_TRANSLATION:
        out.append({"term": term, "code": "", "system": "术语表",
                    "en": ", ".join(TERM_TRANSLATION[term])})
    for item in icd10_for(term):
        out.append({"term": term, "code": item["code"], "system": "ICD-10"})
    for item in icd11_for(term):
        out.append({"term": term, "code": item["code"], "system": "ICD-11"})
    return {"matches": out}


def task_icd11_search(q: str) -> dict:
    items = icd11_for(q)
    if not items:
        for term in TERM_TRANSLATION:
            if q in term:
                items = icd11_for(term)
                if items:
                    break
    return {"items": items}


def main() -> int:
    raw = sys.stdin.read() if not sys.stdin.isatty() else "{}"
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError:
        payload = {"question": raw.strip()}

    task = payload.get("task")
    if task == "title":
        print(json.dumps({"title": make_title(payload.get("text", ""))}, ensure_ascii=False))
        return 0
    if task == "summarize":
        print(json.dumps(summarize(payload.get("text", "")), ensure_ascii=False))
        return 0
    if task == "kg_search":
        print(json.dumps(task_kg_search(payload.get("query", ""), int(payload.get("limit", 20))),
                         ensure_ascii=False))
        return 0
    if task == "kg_neighbors":
        print(json.dumps(task_kg_neighbors(payload.get("node", ""),
                                           int(payload.get("depth", 1)),
                                           int(payload.get("limit", 60))), ensure_ascii=False))
        return 0
    if task == "papers_search":
        print(json.dumps(task_papers_search(payload.get("query", ""),
                                            int(payload.get("top_k", 10))), ensure_ascii=False))
        return 0
    if task == "snomed_lookup":
        print(json.dumps(task_snomed_lookup(payload.get("term", "")), ensure_ascii=False))
        return 0
    if task == "term_lookup":
        print(json.dumps(task_term_lookup(payload.get("term", "")), ensure_ascii=False))
        return 0
    if task == "icd11_search":
        print(json.dumps(task_icd11_search(payload.get("q", "")), ensure_ascii=False))
        return 0

    set_max_tokens(payload.get("max_tokens"))
    question = (payload.get("question") or "").strip()
    if not question:
        print(json.dumps({"error": "question 不能为空"}, ensure_ascii=False))
        return 1

    history = payload.get("history") or []
    summary = payload.get("summary") or ""
    model = payload.get("model")

    if payload.get("stream"):
        for event in ask_stream(question, history, summary, model):
            print(json.dumps(event, ensure_ascii=False), flush=True)
        return 0

    print(json.dumps(ask(question, history, summary, model), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
