"""Ausculta 回答质量基线评测。

指标：
  · 作答率      回答了 / 总数（拒答计为未作答）
  · 检索命中    期望关键词是否出现在引用证据里
  · 引用覆盖    含 [n] 的句子占全部论断句的比例
  · 通用题覆盖  非心血管问题的作答率

输出：reports/eval_baseline.json + 控制台汇总
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import rag_engine as R  # noqa: E402

QUESTIONS = [
    # ---- 心血管（应命中证据、应有引用）----
    ("高血压患者合并糖尿病，降压目标是多少？", ["高血压", "糖尿病"], "cardio"),
    ("射血分数降低的心衰，四联疗法包括哪些药物？", ["心衰", "射血分数", "沙库巴曲"], "cardio"),
    ("房颤患者的卒中风险如何评估？", ["房颤", "卒中", "CHA2DS2"], "cardio"),
    ("急性冠脉综合征患者何时启动抗血小板治疗？", ["急性冠脉", "抗血小板"], "cardio"),
    ("稳定性冠心病患者需要长期用他汀吗？", ["他汀", "冠心病"], "cardio"),
    ("慢性肾病合并高血压，首选哪类降压药？", ["慢性肾", "降压", "ACEI"], "cardio"),
    ("妊娠期高血压可以用哪些降压药？", ["妊娠", "高血压"], "cardio"),
    ("主动脉夹层如何分型与急诊处理？", ["主动脉夹层"], "cardio"),
    ("肺动脉高压的诊断流程是什么？", ["肺动脉高压"], "cardio"),
    ("心脏瓣膜病患者何时需要手术干预？", ["瓣膜"], "cardio"),
    ("利尿剂抵抗的心衰患者如何处理？", ["利尿剂", "心衰"], "cardio"),
    ("β受体阻滞剂在心衰中的作用机制？", ["β受体阻滞剂", "心衰"], "cardio"),
    ("高血压急症与亚急症如何区分？", ["高血压急症"], "cardio"),
    ("冠心病二级预防包含哪些措施？", ["冠心病", "二级预防"], "cardio"),
    ("心房颤动患者抗凝治疗的出血风险如何评估？", ["房颤", "抗凝", "出血"], "cardio"),
    ("心力衰竭患者如何进行容量管理？", ["心衰", "容量"], "cardio"),
    ("心肌梗死后何时开始心脏康复？", ["心肌梗死", "康复"], "cardio"),
    ("难治性高血压的定义与处理？", ["难治性高血压"], "cardio"),
    ("老年高血压患者的降压注意事项？", ["老年", "高血压"], "cardio"),
    ("他汀相关肌肉症状如何处理？", ["他汀", "肌"], "cardio"),

    # ---- 非心血管、但属于医学常识（应作答，不引库证据）----
    ("感冒发烧一般怎么处理？", None, "general"),
    ("腹泻脱水如何补液？", None, "general"),
    ("贫血的常见原因有哪些？", None, "general"),
    ("甲状腺功能亢进有什么表现？", None, "general"),
    ("糖尿病的诊断标准是什么？", None, "general"),
    ("痛风急性发作期怎么处理？", None, "general"),
    ("骨质疏松的非药物干预有哪些？", None, "general"),
    ("失眠的非药物治疗包括什么？", None, "general"),
    ("皮肤过敏瘙痒怎么处理？", None, "general"),
    ("儿童常规疫苗接种有哪些注意事项？", None, "general"),
]

REFUSAL = ("现有证据不足以回答", "未检索到相关内容", "无法回答该问题")


def is_refusal(text: str) -> bool:
    return any(r in (text or "") for r in REFUSAL)


def cite_coverage(answer: str) -> float:
    body = "\n".join(l for l in (answer or "").split("\n") if not l.strip().startswith("#"))
    sentences = [s.strip() for s in re.split(r"(?<=[。；！？])", body) if len(s.strip()) >= 12]
    if not sentences:
        return 0.0
    cited = sum(1 for s in sentences if re.search(r"\[\d+\]", s))
    return cited / len(sentences)


def main() -> int:
    rows = []
    t0 = time.time()
    for i, (q, keys, kind) in enumerate(QUESTIONS, 1):
        start = time.time()
        try:
            res = R.ask(q, history=[], model="deepseek-flash")
        except Exception as exc:  # noqa: BLE001
            rows.append({"q": q, "kind": kind, "error": f"{type(exc).__name__}: {exc}"})
            print(f"[{i:02d}] ERROR {q}")
            continue
        answer = res.get("answer") or ""
        cites = res.get("citations") or []
        blob = json.dumps(cites, ensure_ascii=False)
        hit = None
        if keys:
            hit = any(k in blob for k in keys)
        rows.append({
            "q": q,
            "kind": kind,
            "answered": (not is_refusal(answer)) and len(answer) >= 60,
            "chars": len(answer),
            "citations": len(cites),
            "retrieval_hit": hit,
            "cite_coverage": round(cite_coverage(answer), 3),
            "support_rate": (res.get("verification") or {}).get("support_rate"),
            "downgraded": bool((res.get("verification") or {}).get("downgraded")),
            "secs": round(time.time() - start, 1),
        })
        print(f"[{i:02d}] {kind:8s} 作答={rows[-1]['answered']!s:5s} 证据={len(cites):3d} "
              f"引用覆盖={rows[-1]['cite_coverage']:.2f} 命中={hit} {time.time()-start:.1f}s  {q}")

    cardio = [r for r in rows if r.get("kind") == "cardio" and "error" not in r]
    general = [r for r in rows if r.get("kind") == "general" and "error" not in r]
    summary = {
        "total": len(rows),
        "cardio_answered": sum(r["answered"] for r in cardio),
        "cardio_total": len(cardio),
        "cardio_hit": sum(1 for r in cardio if r["retrieval_hit"]),
        "cardio_cite_cov": round(sum(r["cite_coverage"] for r in cardio) / max(len(cardio), 1), 3),
        "cardio_support": round(
            sum((r.get("support_rate") or 0) for r in cardio if r.get("support_rate") is not None)
            / max(sum(1 for r in cardio if r.get("support_rate") is not None), 1), 3),
        "cardio_downgraded": sum(1 for r in cardio if r.get("downgraded")),
        "general_answered": sum(r["answered"] for r in general),
        "general_total": len(general),
        "elapsed_s": round(time.time() - t0, 1),
    }
    out = ROOT / "reports" / "eval_baseline.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
                   encoding="utf-8")

    print("\n=== 汇总 ===")
    print(f"心血管题  作答 {summary['cardio_answered']}/{summary['cardio_total']}")
    print(f"          检索命中 {summary['cardio_hit']}/{summary['cardio_total']}")
    print(f"          平均引用覆盖 {summary['cardio_cite_cov']:.2f}")
    print(f"          论断支持率 {summary['cardio_support']:.2f}"
          f"（降级表述 {summary['cardio_downgraded']} 题）")
    print(f"通用医学题 作答 {summary['general_answered']}/{summary['general_total']}")
    print(f"耗时 {summary['elapsed_s']}s  明细 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
