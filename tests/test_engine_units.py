"""引擎单元测试：检索术语拆词、重排、引用覆盖、通用通道、域外判定。

不依赖网络：LLM 调用全部用假客户端替换。
运行：python tests/test_engine_units.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import rag_engine as R  # noqa: E402

PASS = FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name} — {detail}")


# ---------- 1. 多词术语必须拆成 token ----------
hits = R.bm25_search("房颤患者的卒中风险如何评估？", top_k=3)
check("BM25 能命中多词术语（房颤→atrial fibrillation）", len(hits) > 0, f"命中 {len(hits)} 条")

hits2 = R.bm25_search("β受体阻滞剂在心衰中的作用机制？", top_k=3)
check("BM25 能命中 β受体阻滞剂", len(hits2) > 0, f"命中 {len(hits2)} 条")

# ---------- 2. 重排 ----------
items = [
    {"title": "unrelated cardiology topic", "snippet": "valve surgery outcomes"},
    {"title": "atrial fibrillation", "snippet": "卒中 风险 评估 CHA2DS2 评分", "type": "guideline"},
]
out = R.rerank("房颤卒中风险评估", items, top_k=2)
check("重排把相关段落排到前面", out[0]["title"] == "atrial fibrillation", out[0]["title"])
check("重排不丢失条目", len(out) == 2, str(len(out)))

# ---------- 3. 引用覆盖 ----------
covered = "结论明确[1]。目标值应个体化[2]。部分患者需联合用药[3]。"
trailing = "结论明确。[1] 目标值应个体化。[2] 部分患者需联合用药。"
check("句号后置引用按 2/3 计", abs(R.citation_coverage(trailing) - 2 / 3) < 1e-6,
      str(R.citation_coverage(trailing)))
check("citation_coverage 全部有引用 = 1.0", abs(R.citation_coverage(covered) - 1.0) < 1e-6,
      str(R.citation_coverage(covered)))

partial = "结论明确。[1] 这一点证据不足仍未定论需要更多研究。"
check("citation_coverage 部分引用 < 1.0", R.citation_coverage(partial) < 1.0,
      str(R.citation_coverage(partial)))

# ---------- 4. 引用约束：覆盖率够高时不再重写 ----------
class FakeClient:
    def __init__(self, text="重写后的答案。[1] 保留结论。[2]", available=True):
        self._text = text
        self.calls = 0
        self._available = available

    def available(self):  # noqa: D401
        return self._available

    def chat(self, system, user, **kw):
        self.calls += 1
        return {"text": self._text, "model": "fake", "usage": {}}


good = "结论如下。[1] 目标值个体化。[2] 需联合评估。[3]"
client = FakeClient()
res = R.enforce_citations("q", good, ["证据一", "证据二"], client, "deepseek-flash")
check("覆盖率达标时不触发重写", client.calls == 0 and res == good, f"calls={client.calls}")

bad = "结论如下。目标值个体化。需联合评估。"
client2 = FakeClient()
res2 = R.enforce_citations("q", bad, ["证据一", "证据二"], client2, "deepseek-flash")
check("覆盖率不足时触发重写", client2.calls == 1, f"calls={client2.calls}")
check("重写结果被采用", "[1]" in res2, res2[:30])

# ---------- 5. 通用通道：无证据时仍作答 ----------
original_general = R.general_answer
try:
    R.general_answer = lambda q, h=None, s=None, m=None: (
        "该问题不属于本系统心血管专科证据范围，以下为通用医学常识，未引用本库证据。感冒多为自限性。",
        "通用通道",
    )
    res = R.ask("感冒发烧一般怎么处理？", history=[], model="deepseek-flash")
    check("域外问题走通用通道并作答", "不属于本系统心血管" in res["answer"], res["answer"][:40])
    check("域外问题不携带库内引用", len(res.get("citations") or []) == 0,
          str(len(res.get("citations") or [])))
finally:
    R.general_answer = original_general

# ---------- 6. 域内问题仍走证据 ----------
res2 = R.ask("高血压患者的降压目标是多少？", history=[], model="deepseek-flash")
check("域内问题检索到证据", len(res2.get("citations") or []) > 0,
      str(len(res2.get("citations") or [])))
check("域内问题不使用通用通道话术", "不属于本系统心血管" not in (res2.get("answer") or ""),
      (res2.get("answer") or "")[:40])

print(f"\n合计 {PASS + FAIL} 项，通过 {PASS}，失败 {FAIL}")
sys.exit(0 if FAIL == 0 else 1)
