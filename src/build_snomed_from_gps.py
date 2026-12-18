"""从 SNOMED CT GPS 发布包构建心血管术语映射。

GPS 包结构（2026-01 版）：
    SnomedINTL_GPSRelease_PRODUCTION_*.txt   TSV：ConceptID / Active / FSN / USPreferredTerm

做法：流式读 TSV，建立 英文首选词 → (conceptId, FSN, 语义标签) 索引，
再拿 term_en.json / icd10_cardio.json 里的英文名去匹配，输出中文 → 编码的映射。

用法：
    python src/build_snomed_from_gps.py --tsv data/raw/gps/SnomedINTL_GPSRelease_PRODUCTION_*.txt
输出：
    data/processed/snomed_cardio.json
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"

TAG_RE = re.compile(r"\(([^()]+)\)\s*$")


# 英式 → 美式拼写归一：GPS 用的是美式拼写
_SPELLING = (
    ("anaemia", "anemia"), ("ischaemia", "ischemia"), ("ischaemic", "ischemic"),
    ("oedema", "edema"), ("oesophageal", "esophageal"), ("dyspnoea", "dyspnea"),
    ("haemorrhage", "hemorrhage"), ("haemorrhagic", "hemorrhagic"),
    ("hyperlipidaemia", "hyperlipidemia"), ("dyslipidaemia", "dyslipidemia"),
    ("tumour", "tumor"), ("colour", "color"), ("behaviour", "behavior"),
    ("paediatric", "pediatric"), ("orthopaedic", "orthopedic"),
    ("leucocyte", "leukocyte"), ("faeces", "feces"), ("aetiology", "etiology"),
)

# 与 SNOMED 首选术语不同形的常见词
_ALIAS = {
    "hypertension": "hypertensive disorder",
    "arrhythmia": "cardiac arrhythmia",
    "palpitation": "palpitations",
    "premature beat": "premature beats",
    "valvular heart disease": "valvular heart disease",
    "coronary artery disease": "coronary arteriosclerosis",
    "coronary heart disease": "coronary heart disease",
    "stable ischaemic heart disease": "ischemic heart disease",
    "beta blocker": "beta blocker",
    "statin": "statin",
    "kawasaki disease": "mucocutaneous lymph node syndrome",
    "aortic stenosis": "aortic valve stenosis",
    "mitral stenosis": "mitral valve stenosis",
    "pulmonary valve stenosis": "pulmonary valve stenosis",
    "tricuspid atresia": "tricuspid atresia",
    "aortic dissection": "aortic dissection",
    "pulmonary oedema": "pulmonary edema",
    "generalised oedema": "generalized edema",
    "oede ma": "edema",
    "stroke": "stroke",
    "hypertensive nephropathy": "hypertensive renal disease",
    "intravenous pharmacotherapy": "intravenous therapy",
    "salt restriction": "low salt diet",
    "blood pressure lowering treatment": "antihypertensive therapy",
    "implantable cardioverter defibrillator": "implantable cardioverter defibrillator",
    "synchronised dc cardioversion": "synchronized dc cardioversion",
}

# 需要剥离的修饰词（来自 ICD 标题）
_DROP = ("without complications", "unspecified", "not specified as haemorrhage or infarction")


def norm(text: str) -> str:
    s = (text or "").lower()
    for uk, us in _SPELLING:
        s = s.replace(uk, us)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for drop in _DROP:
        s = s.replace(drop, "").strip()
    return s


def candidates_for(en: str) -> list[str]:
    """一个英文名生成多个候选写法，按优先级排列。"""
    base = norm(en)
    out = [base]
    if base in _ALIAS:
        out.append(norm(_ALIAS[base]))
    # 去掉括号限定词
    stripped = norm(re.sub(r"\([^()]*\)", "", en))
    if stripped and stripped not in out:
        out.append(stripped)
    # 单数化（palpitations → palpitation）
    if base.endswith("s"):
        out.append(base[:-1])
    return out


def load_target_terms() -> dict[str, str]:
    """中文 → 英文候选名。"""
    zh2en: dict[str, str] = {}
    for name in ("term_en.json", "icd10_cardio.json"):
        path = PROCESSED / name
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if name == "term_en.json":
            for zh, en in data.items():
                zh2en.setdefault(zh, en)
        else:
            for zh, hit in (data.get("terms") or {}).items():
                if hit.get("en"):
                    zh2en.setdefault(zh, hit["en"])
    return {zh: en for zh, en in zh2en.items() if en}


def build_index(tsv: Path) -> dict[str, dict]:
    index: dict[str, dict] = {}
    with tsv.open("r", encoding="utf-8", errors="ignore") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        col = {name: i for i, name in enumerate(header)}
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) <= col.get("USPreferredTerm", 3):
                continue
            if parts[col.get("Active", 1)] != "1":
                continue
            cid = parts[col["ConceptID"]]
            fsn = parts[col["FSN"]]
            pref = parts[col.get("USPreferredTerm", col["FSN"])]
            tag = ""
            m = TAG_RE.search(fsn)
            if m:
                tag = m.group(1).lower()
            for key in {norm(pref), norm(fsn), norm(TAG_RE.sub("", fsn))}:
                if key and key not in index:
                    index[key] = {"concept_id": cid, "preferred": pref, "fsn": fsn, "semantic_tag": tag}
    return index


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tsv", required=True)
    args = ap.parse_args()

    tsv = Path(args.tsv)
    if not tsv.exists():
        print("找不到 TSV:", tsv)
        return 2

    print("读取 GPS 包…")
    index = build_index(tsv)
    print(f"索引条目：{len(index)}")

    targets = load_target_terms()
    print(f"待匹配中文实体：{len(targets)}")

    out: dict[str, dict] = {}
    missed: list[str] = []
    for zh, en in targets.items():
        hit = None
        for cand in candidates_for(en):
            if cand and cand in index:
                hit = index[cand]
                break
        if hit:
            out[zh] = hit
        else:
            missed.append(f"{zh} ({en})")

    if not out:
        print("一条也没匹配上，检查英文名与 GPS 术语是否同形")
        return 1

    PROCESSED.mkdir(parents=True, exist_ok=True)
    path = PROCESSED / "snomed_cardio.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {path}，共 {len(out)} 条；未匹配 {len(missed)} 条")
    for line in missed[:10]:
        print("  未匹配:", line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
