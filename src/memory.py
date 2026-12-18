"""会话摘要：DeepSeek 生成式优先，TextRank 抽取式兜底。

参数来自实测（reports/context_measure.json）：
    token/字符 = 0.596；6 轮约 570 tokens；两种方法都压到 ~10%，DeepSeek 保留实体更全。
"""
from __future__ import annotations

import re

import networkx as nx

from llm_client import DeepSeekClient

SUMMARY_MAX_CHARS = 150     # 摘要上限，实测 150 字 ≈ 90 token
WINDOW_TURNS = 6            # 保留最近 6 轮原文，更早的压进摘要
TRIGGER_EVERY = 6           # 每 6 轮生成一次摘要

SENT_SPLIT = re.compile(r"(?<=[。！？；])")

SYSTEM = (
    "把下面的临床问答对话压缩成不超过 3 句话的摘要。必须保留：疾病名称、关键检查或药物、"
    "以及用户关注的方向（如症状/治疗/诊断）。不要编造对话中没有的内容。"
)


def textrank_summary(text: str, max_chars: int = SUMMARY_MAX_CHARS) -> str:
    """抽取式兜底：句间相似度图 + PageRank 选句，无需模型、离线可用。"""
    sentences = [s.strip() for s in SENT_SPLIT.split(text) if len(s.strip()) >= 8]
    if len(sentences) <= 2:
        return text[:max_chars]

    graph = nx.Graph()
    for i, si in enumerate(sentences):
        set_i = set(si)
        for j in range(i + 1, len(sentences)):
            inter = len(set_i & set(sentences[j]))
            union = len(set_i | set(sentences[j])) or 1
            if inter / union > 0.08:
                graph.add_edge(i, j, weight=inter / union)

    if graph.number_of_edges() == 0:
        return "".join(sentences[:2])[:max_chars]

    scores = nx.pagerank(graph, weight="weight")
    picked, total = [], 0
    for idx, _ in sorted(scores.items(), key=lambda kv: -kv[1]):
        picked.append(idx)
        total += len(sentences[idx])
        if total >= max_chars:
            break
    return "".join(sentences[i] for i in sorted(picked))[:max_chars]


def summarize(text: str) -> dict:
    """返回 {text, method, chars, usage}；LLM 不可用时自动降级。"""
    client = DeepSeekClient()
    if client.available():
        try:
            result = client.chat(SYSTEM, text, max_tokens=220, temperature=0)
            body = result["text"].strip()
            if body:
                return {"text": body, "method": "deepseek", "chars": len(body),
                        "usage": result.get("usage")}
        except Exception:  # noqa: BLE001
            pass
    body = textrank_summary(text)
    return {"text": body, "method": "textrank", "chars": len(body), "usage": None}


def build_history_block(history: list | None, summary: str | None) -> str:
    """拼 Prompt 用的历史块：摘要 + 最近几轮，剥掉旧引用编号。"""
    parts = []
    if summary:
        parts.append(f"【历史摘要】{summary}")
    if history:
        lines = []
        for item in history[-(WINDOW_TURNS * 2):]:
            role = "问" if item.get("role") == "user" else "答"
            content = re.sub(r"\[\d+\]", "", item.get("text", ""))[:160]
            lines.append(f"{role}：{content}")
        parts.append("【最近对话】\n" + "\n".join(lines))
    return ("\n\n".join(parts) + "\n\n") if parts else ""
