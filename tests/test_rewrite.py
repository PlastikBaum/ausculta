"""指代消解测试：20 组两轮对话，分别测「仅规则」和「规则 + LLM 兜底」。

    python tests/test_rewrite.py --mode rule   # 只看规则
    python tests/test_rewrite.py --mode hybrid # 规则 + LLM
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "src" / "rag_engine.py"
PYTHON = sys.executable

# (第一轮问题, 第二轮指代问题, 期望第二轮的实体)
CASES = [
    ("高血压会引起哪些并发症？", "那怎么治疗呢？", "高血压"),
    ("高血压有哪些并发症？", "它的危险因素是什么？", "高血压"),
    ("糖尿病有什么并发症？", "那怎么治疗？", "糖尿病"),
    ("心力衰竭有哪些临床表现？", "该病怎么治疗？", "心力衰竭"),
    ("心房颤动有什么症状？", "这种病危险吗？", "心房颤动"),
    ("心肌梗死的危险因素有哪些？", "那怎么预防？", "心肌梗死"),
    ("冠心病怎么诊断？", "它有哪些并发症？", "冠心病"),
    ("心绞痛有什么表现？", "那用什么药？", "心绞痛"),
    ("高血压怎么治疗？", "那它的病因是什么？", "高血压"),
    ("糖尿病与冠心病有什么关系？", "那怎么控制？", "糖尿病"),
    ("心力衰竭怎么治疗？", "它有哪些症状？", "心力衰竭"),
    ("心房颤动怎么治疗？", "那它有什么并发症？", "心房颤动"),
    ("心肌梗死怎么治疗？", "该病有哪些症状？", "心肌梗死"),
    ("冠心病有哪些危险因素？", "那怎么治疗？", "冠心病"),
    ("高血压的病因是什么？", "那有什么症状？", "高血压"),
    ("糖尿病怎么诊断？", "那怎么治疗？", "糖尿病"),
    ("心绞痛的危险因素？", "那怎么缓解？", "心绞痛"),
    ("心力衰竭的病因？", "那怎么治疗？", "心力衰竭"),
    ("心房颤动的危险因素？", "那怎么治疗？", "心房颤动"),
    ("冠心病的症状？", "那怎么诊断？", "冠心病"),
]


# 难例：省略句、多实体歧义、指代药物、首轮无实体
HARD_CASES = [
    # 「治疗呢？」在高血压/糖尿病两个候选下本身歧义，正确行为是拒绝猜测
    ("高血压和糖尿病有什么关系？", "治疗呢？", "REFUSE"),
    ("高血压和糖尿病有什么关系？", "那它俩怎么控制？", "高血压、糖尿病"),
    ("阿司匹林在冠心病里起什么作用？", "它怎么吃？", "阿司匹林"),
    ("高血压会引起哪些并发症？", "会不会遗传？", "高血压"),
    ("心力衰竭有哪些临床表现？", "用药呢？", "心力衰竭"),
    ("冠心病怎么诊断？", "严重吗？", "冠心病"),
    ("高血压有哪些并发症？", "糖尿病呢？", "糖尿病"),
    ("心肌梗死怎么治疗？", "预防呢？", "心肌梗死"),
    ("心房颤动有什么症状？", "危险吗？", "心房颤动"),
    ("糖尿病怎么诊断？", "饮食呢？", "糖尿病"),
]
CASES = CASES  # 兼容

def run_engine(payload: dict) -> dict:
    env = dict(os.environ)
    env["REWRITE_MODE"] = os.environ.get("REWRITE_MODE", "hybrid")
    proc = subprocess.run(
        [PYTHON, str(ENGINE)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        env=env,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:300])
    return json.loads(proc.stdout.decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="hybrid", choices=["rule", "hybrid"])
    ap.add_argument("--suite", default="easy", choices=["easy", "hard"])
    args = ap.parse_args()
    os.environ["REWRITE_MODE"] = args.mode

    cases = CASES if args.suite == "easy" else HARD_CASES
    hits = 0
    llm_used = 0
    errors = []
    for i, (q1, q2, expected) in enumerate(cases, 1):
        try:
            first = run_engine({"question": q1, "deid_confirmed": True})
            history = [
                {"role": "user", "text": q1},
                {"role": "assistant", "text": first["answer"],
                 "entities": [e["node"] for e in first["entities"]]},
            ]
            second = run_engine({"question": q2, "deid_confirmed": True, "history": history})
            meta = second["meta"]
            entity = meta.get("rewrite_entity")
            method = meta.get("rewrite_method")
            if method == "llm":
                llm_used += 1
            if expected == "REFUSE":
                ok = entity is None
            elif expected == "ANY":
                ok = entity is not None
            else:
                ok = entity == expected
            hits += 1 if ok else 0
            print(f"{i:>2}. {q2[:14]:<16} 期望 {expected:<10} 得到 {str(entity):<10} "
                  f"方法 {str(method):<6} {'✓' if ok else '✗'}")
            if not ok:
                errors.append((q2, expected, entity, meta.get("rewritten_query")))
        except Exception as exc:  # noqa: BLE001
            print(f"{i:>2}. 失败: {exc}")
            errors.append((q2, expected, "EXC", str(exc)))

    total = len(cases)
    print(f"\n模式 {args.mode}：正确 {hits}/{total}（{hits/total:.0%}），"
          f"其中 LLM 补全 {llm_used} 次")
    out = ROOT / "reports" / f"rewrite_test_{args.suite}_{args.mode}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "mode": args.mode, "total": total, "correct": hits,
        "llm_used": llm_used, "errors": errors,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("结果:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
