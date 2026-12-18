"""把 SNOMED CT GPS 导出文件转成引擎可读的映射。

用法：
    python src/fetch_snomed.py --tsv data/raw/snomed_gps_cardio.tsv

TSV 期望三列（顺序不限，按表头识别）：
    concept_id    term_zh    term_en
输出：data/processed/snomed_cardio.json
    {"高血压": {"concept_id": "38341003", "preferred": "Hypertension"}}

若拿不到 GPS 发布包，本脚本会提示，引擎侧保持“未接入”状态，不伪造编码。
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"


def parse(tsv: Path) -> dict:
    out: dict[str, dict] = {}
    with tsv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for row in reader:
            concept_id = (row.get("concept_id") or "").strip()
            zh = (row.get("term_zh") or "").strip()
            en = (row.get("term_en") or "").strip()
            if not concept_id or not zh:
                continue
            out[zh] = {"concept_id": concept_id, "preferred": en or zh}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tsv", default=str(ROOT / "data" / "raw" / "snomed_gps_cardio.tsv"))
    args = ap.parse_args()

    src = Path(args.tsv)
    if not src.exists():
        print(f"未找到 {src}")
        print("SNOMED CT GPS 需在 UMLS/SNOMED 官网登记后下载心血管子集，导出为 TSV 再运行本脚本。")
        print("未接入期间，接口 /api/v1/term/lookup 会返回空 snomed 字段（不做任何伪造）。")
        return 2

    mapping = parse(src)
    if not mapping:
        print("TSV 中没有可解析的行（需要表头 concept_id / term_zh / term_en）")
        return 1

    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "snomed_cardio.json"
    out.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {out}，共 {len(mapping)} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
