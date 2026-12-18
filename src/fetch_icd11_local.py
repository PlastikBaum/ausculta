"""从本机 ICD-API 拉取心血管编码（ICD-11 MMS）。

前提：已安装 ICD-API Windows 服务，默认 http://localhost:8382，
      appsettings.json 里 authorizationNotRequired=true（本机默认）。

用法：
    python src/fetch_icd11_local.py
    python src/fetch_icd11_local.py --base http://localhost:8382 --release 2026-01

输出：data/processed/icd11_cardio.json
    {"高血压": {"code": "BA00.Z", "title": "Essential hypertension, unspecified", "uri": "..."}}
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"

TAG_RE = re.compile(r"<[^>]+>")


def clean(text: str) -> str:
    return TAG_RE.sub("", text or "").strip()


def search(base: str, release: str, term: str, lang: str = "en", limit: int = 5) -> list[dict]:
    url = f"{base}/icd/release/11/{release}/mms/search?q={urllib.parse.quote(term)}"
    req = urllib.request.Request(url, headers={
        "API-Version": "v2",
        "Accept": "application/json",
        "Accept-Language": lang,
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = []
    for ent in (data.get("destinationEntities") or [])[:limit]:
        items.append({
            "code": ent.get("theCode") or "",
            "title": clean(ent.get("title")),
            "uri": ent.get("id") or "",
            "is_leaf": bool(ent.get("isLeaf")),
        })
    return [i for i in items if i["code"]]


def load_terms() -> dict[str, str]:
    """中文 → 英文查询词。优先 term_en.json，其次 icd10_cardio.json 的英文标题。"""
    zh2en: dict[str, str] = {}
    term_en = PROCESSED / "term_en.json"
    if term_en.exists():
        for zh, en in json.loads(term_en.read_text(encoding="utf-8")).items():
            if en:
                zh2en[zh] = en
    icd10 = PROCESSED / "icd10_cardio.json"
    if icd10.exists():
        for zh, hit in json.loads(icd10.read_text(encoding="utf-8")).get("terms", {}).items():
            zh2en.setdefault(zh, hit.get("en", ""))
    return {zh: en for zh, en in zh2en.items() if en}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8382")
    ap.add_argument("--release", default="2026-01")
    ap.add_argument("--limit-entities", type=int, default=120)
    args = ap.parse_args()

    terms = load_terms()
    print(f"待查询实体：{len(terms)} 个")

    out: dict[str, dict] = {}
    failed: list[str] = []
    for i, (zh, en) in enumerate(list(terms.items())[: args.limit_entities], 1):
        try:
            hits = search(args.base, args.release, en)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{zh}: {exc}")
            continue
        if not hits:
            failed.append(f"{zh}: 无匹配")
            continue
        # 优先取“标题含查询词且是叶节点”的第一条
        best = hits[0]
        low = en.lower()
        for hit in hits:
            if low.split()[0] in hit["title"].lower() and hit["is_leaf"]:
                best = hit
                break
        out[zh] = {"code": best["code"], "title": best["title"], "uri": best["uri"]}
        if i % 20 == 0:
            print(f"  已处理 {i} 个…")

    if not out:
        print("没有任何结果，检查服务是否在运行：", args.base)
        return 1

    PROCESSED.mkdir(parents=True, exist_ok=True)
    path = PROCESSED / "icd11_cardio.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {path}，共 {len(out)} 条；失败 {len(failed)} 条")
    for line in failed[:8]:
        print("  失败:", line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
