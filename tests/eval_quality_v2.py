"""回答质量评测 v2：60 题、分类、固定温度、可重复取中位数。

类别：
  cardio    有指南覆盖的心血管问题（应作答、应引用）
  general   非心血管医学常识（应作答、不引库证据）
  refusal   指南未覆盖 / 证据不足（应明确说明缺什么，不硬编）
  dosage    剂量与目标值（数值必须来自证据）

用法：
  python tests/eval_quality.py                # 跑一遍
  python tests/eval_quality.py --repeat 2     # 跑两遍取中位数
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("RAG_TEMPERATURE", "0")
os.environ.setdefault("RAG_CACHE", "0")

import rag_engine as R  # noqa: E402

QUESTIONS: list[tuple[str, str, str]] = [
    # ---- cardio：有指南覆盖 ----
    ("高血压患者合并糖尿病，降压目标是多少？", "cardio", "hypertension"),
    ("射血分数降低的心衰，四联疗法包括哪些药物？", "cardio", "heart failure"),
    ("心衰患者出现水肿怎么处理？", "cardio", "heart failure"),
    ("心衰患者运动康复怎么安排？", "cardio", "heart failure"),
    ("房颤患者的卒中风险如何评估？", "cardio", "atrial fibrillation"),
    ("房颤患者何时启动抗凝？", "cardio", "atrial fibrillation"),
    ("急性冠脉综合征患者何时启动抗血小板治疗？", "cardio", "acs"),
    ("ACS 患者首选哪种 P2Y12 抑制剂？", "cardio", "acs"),
    ("稳定性冠心病患者需要长期用他汀吗？", "cardio", "lipids"),
    ("血脂控制目标是多少？", "cardio", "lipids"),
    ("他汀相关肌肉症状如何处理？", "cardio", "lipids"),
    ("慢性肾病合并高血压，首选哪类降压药？", "cardio", "ckd"),
    ("慢性肾病患者何时需要转诊肾内科？", "cardio", "ckd"),
    ("稳定型心绞痛的一线用药是什么？", "cardio", "stable angina"),
    ("心绞痛患者硝酸酯如何服用？", "cardio", "stable angina"),
    ("心房颤动患者抗凝治疗的出血风险如何评估？", "cardio", "atrial fibrillation"),
    ("心衰患者如何监测肾功能和电解质？", "cardio", "heart failure"),
    ("高血压患者家庭自测血压怎么测？", "cardio", "hypertension"),
    ("老年高血压患者的降压注意事项？", "cardio", "hypertension"),
    ("心衰患者需要接种哪些疫苗？", "cardio", "heart failure"),

    # ---- dosage：数值必须来自证据 ----
    ("阿托伐他汀用于二级预防的剂量是多少？", "dosage", "lipids"),
    ("高血压患者诊室血压目标值是多少？", "dosage", "hypertension"),
    ("心衰患者使用 β受体阻滞剂的起始剂量？", "dosage", "heart failure"),
    ("房颤抗凝的 CHA2DS2-VASc 评分阈值是多少？", "dosage", "atrial fibrillation"),
    ("慢性肾病患者 eGFR 低于多少需要调整用药？", "dosage", "ckd"),

    # ---- refusal：指南未覆盖或证据不足，应说明缺什么 ----
    ("主动脉夹层如何分型与急诊处理？", "refusal", ""),
    ("肺动脉高压的诊断流程是什么？", "refusal", ""),
    ("高血压急症与亚急症如何区分？", "refusal", ""),
    ("心脏瓣膜病患者何时需要手术干预？", "refusal", ""),
    ("肥厚型心肌病的遗传咨询怎么做？", "refusal", ""),

    # ---- general：非心血管医学常识 ----
    ("感冒发烧一般怎么处理？", "general", ""),
    ("腹泻脱水如何补液？", "general", ""),
    ("贫血的常见原因有哪些？", "general", ""),
    ("甲状腺功能亢进有什么表现？", "general", ""),
    ("糖尿病的诊断标准是什么？", "general", ""),
    ("痛风急性发作期怎么处理？", "general", ""),
    ("骨质疏松的非药物干预有哪些？", "general", ""),
    ("失眠的非药物治疗包括什么？", "general", ""),
    ("皮肤过敏瘙痒怎么处理？", "general", ""),
    ("儿童常规疫苗接种有哪些注意事项？", "general", ""),
    ("幽门螺杆菌怎么治疗？", "general", ""),
    ("偏头痛急性期用什么药？", "general", ""),
    ("湿疹日常护理要注意什么？", "general", ""),
    ("缺铁性贫血怎么补铁？", "general", ""),
    ("尿路感染一般怎么处理？", "general", ""),

    # ---- 更多 cardio（补充覆盖）----
    ("心衰患者限盐限水的要求是什么？", "cardio", "heart failure"),
    ("房颤患者复律前后如何抗凝？", "cardio", "atrial fibrillation"),
    ("ACS 患者出院后二级预防包括哪些？", "cardio", "acs"),
    ("高血压合并慢性肾病如何选药？", "cardio", "ckd"),
    ("他汀不耐受时如何调整方案？", "cardio", "lipids"),
    ("稳定性心绞痛患者何时需要血运重建？", "cardio", "stable angina"),
    ("心衰合并房颤如何管理心率？", "cardio", "heart failure"),
    ("白大衣高血压怎么判断？", "cardio", "hypertension"),
    ("慢性肾病患者如何控制蛋白尿？", "cardio", "ckd"),
    ("心肌梗死后多久开始心脏康复？", "cardio", "heart failure"),
    ("抗血小板治疗期间需要监测什么？", "cardio", "acs"),
    ("高血压患者何时开始联合用药？", "cardio", "hypertension"),
    ("射血分数保留的心衰怎么治？", "cardio", "heart failure"),
    ("房颤患者导管消融的适应证？", "cardio", "atrial fibrillation"),
    ("血脂异常患者多久复查一次？", "cardio", "lipids"),
]

REFUSAL_PAT = ("现有证据不足", "未检索到相关", "无法回答", "证据未给出", "证据不足")
HEDGE = ("不建议", "无法给出", "证据未涵盖", "不在本系统")


def sentences(answer: str) -> list[str]:
    body = "\n".join(l for l in (answer or "").split("\n") if not l.strip().startswith("#"))
    return [s.strip() for s in re.split(r"(?<=[。；！？])", body) if len(s.strip()) >= 12]


def cite_coverage(answer: str) -> float:
    body = "\n".join(l for l in (answer or "").split("\n") if not l.strip().startswith("#"))
    body = re.sub(r"([。；！？])\s*(\[\d+(?:[,\-–]\d+)*\])", r"\2\1", body)
    ss = sentences(body)
    if not ss:
        return 0.0
    return sum(1 for s in ss if re.search(r"\[\d+", s)) / len(ss)


def is_refusal(text: str) -> bool:
    """只有开头就是拒答、且篇幅很短，才算未作答；长答案里提到“证据不足”不算。"""
    head = (text or "").strip()[:60]
    if len(text or "") >= 200:
        return False
    return any(p in head for p in REFUSAL_PAT)


def numeric_grounded(answer: str, citations: list[dict]) -> bool | None:
    """答案里的数字是否都出现在被引证据中；无数字返回 None。"""
    nums = re.findall(r"\d+(?:\.\d+)?", answer or "")
    nums = [n for n in nums if n not in ("1", "2", "3", "4", "5")]  # 忽略引用编号
    if not nums:
        return None
    blob = json.dumps(citations, ensure_ascii=False)
    return all(n in blob for n in nums)


def run_once(questions) -> list[dict]:
    rows = []
    for i, (q, kind, topic) in enumerate(questions, 1):
        start = time.time()
        try:
            res = R.ask(q, history=[], model="deepseek-flash")
        except Exception as exc:  # noqa: BLE001
            rows.append({"q": q, "kind": kind, "error": f"{type(exc).__name__}"})
            print(f"[{i:02d}] ERROR {q}")
            continue
        answer = res.get("answer") or ""
        cites = res.get("citations") or []
        row = {
            "q": q, "kind": kind, "topic": topic,
            "answered": (not is_refusal(answer)) and len(answer) >= 150,
            "chars": len(answer),
            "citations": len(cites),
            "cite_coverage": round(cite_coverage(answer), 3),
            "numeric_grounded": numeric_grounded(answer, cites),
            "secs": round(time.time() - start, 1),
            "degraded": bool(res.get("degraded")),
            "zh_cited": sum(1 for c in cites if c.get("type") == "guideline_zh"),
            "types": [c.get("type") for c in cites][:8],
            "structure_ok": bool((((res.get("verification") or {}).get("structure") or {}).get("present") or []) and
                                 len(((res.get("verification") or {}).get("structure") or {}).get("present") or []) == 4),
            "answer_head": (answer or "")[:220],
        }
        rows.append(row)
        flag = "✓" if row["answered"] else "✗"
        print(f"[{i:02d}] {kind:8s} {flag} 证据={row['citations']:3d} 覆盖={row['cite_coverage']:.2f} "
              f"{row['secs']:4.1f}s  {q[:26]}")
    return rows


def summarize(rows: list[dict]) -> dict:
    def pick(kind):
        return [r for r in rows if r["kind"] == kind and "error" not in r]

    out = {}
    for kind in ("cardio", "dosage", "refusal", "general"):
        subset = pick(kind)
        if not subset:
            continue
        out[kind] = {
            "n": len(subset),
            "answered": sum(1 for r in subset if r["answered"]),
            "cite_cov": round(statistics.mean(r["cite_coverage"] for r in subset), 3),
            "numeric_ok": sum(1 for r in subset if r["numeric_grounded"] is True),
            "zh_with_evidence": sum(1 for r in subset if r.get("zh_cited")),
            "structure_ok": sum(1 for r in subset if r.get("structure_ok")),
            "numeric_checked": sum(1 for r in subset if r["numeric_grounded"] is not None),
        }
    return out


GATE_PATH = ROOT / "tests" / "gate_thresholds.json"
DEFAULT_GATE = {
    "cardio_answered_ratio": 0.85,
    "cardio_cite_cov": 0.40,
    "dosage_numeric_ratio": 0.80,
    "general_answered_ratio": 0.80,
}


def load_gate() -> dict:
    if GATE_PATH.exists():
        try:
            return {**DEFAULT_GATE, **json.loads(GATE_PATH.read_text(encoding="utf-8"))}
        except json.JSONDecodeError:
            pass
    return dict(DEFAULT_GATE)


def gate(final: dict) -> tuple[bool, list[str]]:
    """按阈值判定是否通过；返回 (是否通过, 未达标项)。"""
    g = load_gate()
    fails: list[str] = []

    c = final.get("cardio") or {}
    if c:
        ratio = c.get("answered", 0) / c.get("n", 1)
        if ratio < g["cardio_answered_ratio"]:
            fails.append(f"cardio 作答率 {ratio:.2f} < {g['cardio_answered_ratio']}")
        if round(c.get("cite_cov", 0), 2) < g["cardio_cite_cov"]:
            fails.append(f"cardio 引用覆盖 {c['cite_cov']:.2f} < {g['cardio_cite_cov']}")

    d = final.get("dosage") or {}
    if d and d.get("numeric_checked"):
        ratio = d.get("numeric_ok", 0) / d["numeric_checked"]
        if ratio < g["dosage_numeric_ratio"]:
            fails.append(f"dosage 数值可核率 {ratio:.2f} < {g['dosage_numeric_ratio']}")

    gen = final.get("general") or {}
    if gen:
        ratio = gen.get("answered", 0) / gen.get("n", 1)
        if ratio < g["general_answered_ratio"]:
            fails.append(f"general 作答率 {ratio:.2f} < {g['general_answered_ratio']}")

    return (not fails), fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 题，用于快速验证")
    ap.add_argument("--gate", action="store_true", help="按阈值判定，不达标返回非零")
    args = ap.parse_args()

    questions = QUESTIONS[:args.limit] if args.limit else QUESTIONS
    all_runs = []
    for run in range(max(1, args.repeat)):
        print(f"\n{'='*60}\n第 {run + 1} 轮（temperature=0）")
        all_runs.append(run_once(questions))

    summaries = [summarize(r) for r in all_runs]
    final = {}
    for kind in summaries[0]:
        final[kind] = {
            k: statistics.median([s[kind][k] for s in summaries])
            for k in summaries[0][kind]
        }

    print(f"\n{'='*60}\n汇总（{len(questions)} 题，{len(all_runs)} 轮，取中位数）")
    for kind, m in final.items():
        extra = f"，数值可核 {m['numeric_ok']}/{m['numeric_checked']}" if m["numeric_checked"] else ""
        struct = f"，结构完整 {int(m.get('structure_ok', 0))}/{int(m['n'])}" if kind == "cardio" else ""
        zh = f"，中文证据 {int(m.get('zh_with_evidence', 0))}/{int(m['n'])}" if kind in ("cardio", "dosage") else ""
        print(f"  {kind:8s} 作答 {int(m['answered'])}/{int(m['n'])}  引用覆盖 {m['cite_cov']:.2f}{extra}{struct}{zh}")

    ok, fails = gate(final)
    print("\n门禁: " + ("通过" if ok else "未通过"))
    for f in fails:
        print("  ✗", f)

    out = ROOT / "reports" / "eval_v2.json"
    out.write_text(json.dumps({"final": final, "gate": {"ok": ok, "fails": fails},
                               "runs": all_runs}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"\n明细: {out}")
    if args.gate and not ok:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
