"""测量：上下文随轮数增长的成本，以及两种摘要方案的压缩比与关键信息保留。

    python tests/measure_context.py

产出 reports/context_measure.json，用于给「窗口大小 / 摘要触发轮数 / 摘要长度」定参数。
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import rag_engine as R  # noqa: E402

QUESTIONS = [
    "高血压会引起哪些并发症？",
    "高血压怎么治疗？",
    "心力衰竭有哪些临床表现？",
    "心力衰竭怎么治疗？",
    "糖尿病与冠心病有什么关系？",
    "心房颤动有什么症状？",
    "阿司匹林在冠心病里起什么作用？",
    "心肌梗死的危险因素有哪些？",
    "心绞痛如何诊断？",
    "他汀类药物有什么证据支持？",
]

KEY_ENTITIES = ["高血压", "心力衰竭", "冠心病", "心房颤动", "心肌梗死", "糖尿病", "心绞痛"]

SENT_SPLIT = re.compile(r"(?<=[。！？；])")


def char_tokens(text: str, ratio: float) -> int:
    """用实测的「token/字符」比例估算 token 数。"""
    return int(len(text) * ratio)


def textrank_summarize(text: str, max_chars: int = 150) -> str:
    """抽取式摘要：句子相似度图 + PageRank 选句（networkx 自带 pagerank）。"""
    sentences = [s.strip() for s in SENT_SPLIT.split(text) if len(s.strip()) >= 8]
    if len(sentences) <= 2:
        return text[:max_chars]
    # 句子相似度：共用字面的字的 Jaccard
    graph = nx.Graph()
    for i, si in enumerate(sentences):
        set_i = set(si)
        for j in range(i + 1, len(sentences)):
            inter = len(set_i & set(sentences[j]))
            union = len(set_i | set(sentences[j])) or 1
            sim = inter / union
            if sim > 0.08:
                graph.add_edge(i, j, weight=sim)
    if graph.number_of_edges() == 0:
        return "".join(sentences[:2])[:max_chars]
    scores = nx.pagerank(graph, weight="weight")
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    picked, total = [], 0
    for idx, _ in ranked:
        picked.append(idx)
        total += len(sentences[idx])
        if total >= max_chars:
            break
    return "".join(sentences[i] for i in sorted(picked))


def deepseek_summarize(text: str, max_chars: int = 150) -> tuple[str, dict]:
    client = R.DeepSeekClient()
    if not client.available():
        return "", {}
    system = (
        "把下面的临床问答对话压缩成不超过 3 句话的摘要，必须保留：疾病名称、关键检查或药物、"
        "以及用户关注的方向（如症状/治疗/诊断）。不要编造对话中没有的内容。"
    )
    result = client.chat(system, text, max_tokens=220, temperature=0)
    return result["text"], result["usage"]


def main() -> int:
    turns = []
    total_completion = 0
    total_prompt = 0
    for q in QUESTIONS:
        res = R.ask(q)
        usage = (res["meta"].get("usage") or {})
        total_prompt += int(usage.get("prompt_tokens") or 0)
        total_completion += int(usage.get("completion_tokens") or 0)
        turns.append({"q": q, "a": res["answer"]})
        print(f"  {q[:16]:<18} 回答 {len(res['answer']):>4} 字  "
              f"prompt {usage.get('prompt_tokens')} / completion {usage.get('completion_tokens')}")

    # 实测 token/字符 比：completion tokens ÷ 回答字符数
    answer_chars = sum(len(t["a"]) for t in turns)
    ratio = total_completion / answer_chars if answer_chars else 0.7
    print(f"\n实测比例：{total_completion} tokens / {answer_chars} 字 = {ratio:.3f} token/字")

    # 各窗口的上下文成本
    windows = [3, 6, 9, 12]
    window_cost = []
    for w in windows:
        subset = turns[:w]
        chars = sum(len(t["q"]) + len(t["a"]) for t in subset)
        window_cost.append({"turns": w, "chars": chars, "tokens": char_tokens("x" * chars, ratio)})
        print(f"  窗口 {w:>2} 轮：{chars:>5} 字 ≈ {window_cost[-1]['tokens']:>5} tokens")

    transcript = "\n".join(f"用户：{t['q']}\n助手：{t['a']}" for t in turns)
    print(f"\n完整对话：{len(transcript)} 字 ≈ {char_tokens(transcript, ratio)} tokens")

    # TextRank
    tr = textrank_summarize(transcript, max_chars=150)
    tr_ratio = len(tr) / len(transcript)
    tr_kept = [e for e in KEY_ENTITIES if e in tr]
    print(f"TextRank：{len(tr)} 字（压缩到 {tr_ratio:.1%}），保留实体 {tr_kept}")

    # DeepSeek
    ds, ds_usage = deepseek_summarize(transcript, max_chars=150)
    ds_ratio = len(ds) / len(transcript) if ds else 0
    ds_kept = [e for e in KEY_ENTITIES if e in ds]
    if ds:
        print(f"DeepSeek：{len(ds)} 字（压缩到 {ds_ratio:.1%}），保留实体 {ds_kept}，"
              f"用量 {ds_usage.get('total_tokens')} tokens")
        print(f"  摘要：{ds[:120]}")

    payload = {
        "token_per_char": round(ratio, 3),
        "window_cost": window_cost,
        "transcript_chars": len(transcript),
        "transcript_tokens": char_tokens(transcript, ratio),
        "textrank": {"chars": len(tr), "ratio": round(tr_ratio, 3), "entities": tr_kept, "text": tr},
        "deepseek": {"chars": len(ds), "ratio": round(ds_ratio, 3), "entities": ds_kept,
                     "text": ds, "usage": ds_usage},
        "avg_answer_chars": int(statistics.mean(len(t["a"]) for t in turns)),
    }
    out = ROOT / "reports" / "context_measure.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n结果写入", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
