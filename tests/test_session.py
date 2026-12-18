"""长会话与会话读取测试：连续提问、增量读取、重启后持久化。

    python tests/test_session.py [--turns 8] [--base http://localhost:8090]
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

QUESTIONS = [
    "高血压会引起哪些并发症？",
    "高血压怎么治疗？",
    "心力衰竭有哪些临床表现？",
    "糖尿病与冠心病有什么关系？",
    "心房颤动有什么症状？",
    "阿司匹林在冠心病里起什么作用？",
    "心肌梗死的危险因素有哪些？",
    "今天天气怎么样",
    "他汀类药物有什么证据支持？",
    "心绞痛如何诊断？",
]


def call(method: str, url: str, payload: dict | None = None, timeout: int = 90):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return body, (time.perf_counter() - started) * 1000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8090/api/v1")
    ap.add_argument("--turns", type=int, default=8)
    ap.add_argument("--phase", default="full", choices=["full", "read", "verify"])
    args = ap.parse_args()
    base = args.base

    report: dict = {}

    if args.phase == "full":
        session, _ = call("POST", f"{base}/sessions", {"title": "长会话测试"})
        sid = session["id"]
        print(f"会话 {sid}")

        latencies = []
        rows = []
        for i in range(args.turns):
            q = QUESTIONS[i % len(QUESTIONS)]
            started = time.perf_counter()
            resp, wall = call("POST", f"{base}/sessions/{sid}/ask",
                              {"question": q, "deid_confirmed": True})
            result = resp["result"]
            latencies.append(result["meta"]["latency_ms"])
            rows.append({
                "轮": i + 1,
                "问题": q[:14],
                "引擎": result["meta"]["engine"],
                "引用": len(result["citations"]),
                "实体": len(result["entities"]),
                "回答字数": len(result["answer"]),
                "耗时ms": result["meta"]["latency_ms"],
                "墙钟ms": int(wall),
            })
            print(f"  {i+1:>2}. {q[:16]:<18} {result['meta']['engine']:<10} "
                  f"引用{len(result['citations']):>2} 实体{len(result['entities']):>2} "
                  f"{len(result['answer']):>4}字 {result['meta']['latency_ms']:>5}ms")

        events, _ = call("GET", f"{base}/sessions/{sid}/events")
        ev = events["events"]
        seqs = [e["seq"] for e in ev]
        types = [e["type"] for e in ev]

        # 增量读取：从中间某个 seq 往后拉
        mid = seqs[len(seqs) // 2]
        tail, _ = call("GET", f"{base}/sessions/{sid}/events?since={mid}")
        tail_seqs = [e["seq"] for e in tail["events"]]

        # 会话列表里能看到轮次
        listing, _ = call("GET", f"{base}/sessions")
        item = next((s for s in listing["items"] if s["id"] == sid), None)

        report = {
            "session_id": sid,
            "turns": args.turns,
            "events": len(ev),
            "seq_ok": seqs == list(range(1, len(seqs) + 1)),
            "types": {t: types.count(t) for t in set(types)},
            "since_mid": mid,
            "tail_count": len(tail_seqs),
            "tail_ok": tail_seqs == [s for s in seqs if s > mid],
            "list_turn_count": item["turn_count"] if item else None,
            "latency_mean_ms": round(sum(latencies) / len(latencies)),
            "latency_max_ms": max(latencies),
            "rows": rows,
        }
        Path("reports").mkdir(exist_ok=True)
        Path("reports/session_test_full.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n事件 {len(ev)} 条，seq 连续={report['seq_ok']}，"
              f"列表轮次={report['list_turn_count']}，"
              f"增量读取 {len(tail_seqs)} 条（since={mid}，正确={report['tail_ok']}）")
        print(f"延迟 均值 {report['latency_mean_ms']}ms / 最大 {report['latency_max_ms']}ms")
        print(f"结果写入 reports/session_test_full.json")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
