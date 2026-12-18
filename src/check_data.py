"""启动前自检：关键数据文件是否存在、规模是否合理。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"

CHECKS = [
    ("kg.graphml", "知识图谱", None),
    ("pubmed_cardio.jsonl", "文献摘要", 400),
    ("cmeie_triples.jsonl", "三元组", 1000),
    ("term_en.json", "英中术语", 100),
    ("snomed_cardio.json", "SNOMED 映射", 50),
    ("icd11_cardio.json", "ICD-11 映射", 50),
    ("icd10_cardio.json", "ICD-10 映射", 50),
]


def lines(path: Path) -> int:
    with path.open("r", encoding="utf-8") as fh:
        return sum(1 for _ in fh)


def main() -> int:
    ok = True
    for name, label, minimum in CHECKS:
        path = PROC / name
        if not path.exists():
            print(f"缺失  {label:12s} {path.name}")
            ok = False
            continue
        if name.endswith(".jsonl"):
            n = lines(path)
        elif name.endswith(".json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            inner = data.get("terms") if isinstance(data, dict) else None
            n = len(inner) if isinstance(inner, dict) else sum(1 for k in data if not str(k).startswith("_"))
        else:
            n = path.stat().st_size
        flag = ""
        if minimum and isinstance(n, int) and n < minimum:
            flag = f"  ← 少于预期 {minimum}"
            ok = False
        print(f"OK    {label:12s} {n}{flag}")

    guides = PROC / "guidelines.jsonl"
    if guides.exists():
        print(f"OK    指南语料     {lines(guides)} 段")

    print()
    print("通过" if ok else "有问题，请按 docs/data-licence.md 准备数据")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
