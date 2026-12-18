"""ICD-11 查询脚本（WHO ICD API，OAuth 2.0）。

用法：
    set ICD_CLIENT_ID=...        # WHO ICD-11 API 的 client id
    set ICD_CLIENT_SECRET=...
    python src/fetch_icd11.py --terms 高血压 心力衰竭 心房颤动

输出：data/processed/icd11_cardio.json
    {"高血压": {"code": "BA00", "title": "Essential (primary) hypertension", "uri": "..."}}

没有凭据时脚本会明确退出（exit 2），引擎侧保持“未接入”，不伪造编码。
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"

TOKEN_URL = "https://icdaccessmanagement.who.int/connect/token"
SEARCH_URL = "https://id.who.int/icd/entity/search"


def get_token(client_id: str, client_secret: str) -> str:
    body = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "icdapi_access",
        "grant_type": "client_credentials",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())["access_token"]


def search(token: str, term: str) -> dict | None:
    url = f"{SEARCH_URL}?q={urllib.parse.quote(term)}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept-Language": "en",
        "API-Version": "v2",
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    entities = data.get("destinationEntities") or []
    if not entities:
        return None
    top = entities[0]
    return {
        "code": top.get("theCode") or "",
        "title": top.get("title") or "",
        "uri": top.get("id") or "",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terms", nargs="*", default=[
        "hypertension", "heart failure", "atrial fibrillation", "angina pectoris",
        "myocardial infarction", "cardiomyopathy",
    ])
    args = ap.parse_args()

    client_id = os.environ.get("ICD_CLIENT_ID", "")
    client_secret = os.environ.get("ICD_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        print("缺少 ICD_CLIENT_ID / ICD_CLIENT_SECRET（WHO ICD-11 API 需先注册应用）。")
        print("未接入期间，接口 /api/v1/term/lookup 的 icd11 字段为空，不做任何伪造。")
        return 2

    token = get_token(client_id, client_secret)
    out: dict[str, dict] = {}
    for term in args.terms:
        try:
            hit = search(token, term)
        except Exception as exc:  # noqa: BLE001
            print(f"{term}: 查询失败 {exc}")
            continue
        if hit:
            out[term] = hit
            print(f"{term} → {hit['code']} {hit['title']}")

    if not out:
        print("没有查到任何条目")
        return 1

    PROCESSED.mkdir(parents=True, exist_ok=True)
    path = PROCESSED / "icd11_cardio.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已写入 {path}，共 {len(out)} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
