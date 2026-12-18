"""生成评测图：报告用（250 dpi PNG）。

输入: reports/eval_v2.json, reports/eval_v2_before_zh.json
输出: reports/figures/fig_eval_*.png
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
FIG = REPORTS / "figures"
FIG.mkdir(parents=True, exist_ok=True)

# 中文
for name in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC"):
    try:
        font_manager.findfont(name, fallback_to_default=False)
        plt.rcParams["font.sans-serif"] = [name]
        break
    except Exception:  # noqa: BLE001
        continue
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 250

after = json.loads((REPORTS / "eval_v2.json").read_text(encoding="utf-8"))
before = json.loads((REPORTS / "eval_v2_before_zh.json").read_text(encoding="utf-8"))
a = after["final"]

# 图 1：四类题的多指标
labels = ["心血管", "剂量题", "未覆盖题", "通用题"]
keys = ["cardio", "dosage", "refusal", "general"]
answered = [a[k]["answered"] / a[k]["n"] for k in keys]
coverage = [a[k]["cite_cov"] for k in keys]
numeric = [(a[k]["numeric_ok"] / a[k]["numeric_checked"]) if a[k]["numeric_checked"] else 0 for k in keys]
zh = [a[k].get("zh_with_evidence", 0) / a[k]["n"] for k in keys]

x = range(len(labels))
w = 0.2
fig, ax = plt.subplots(figsize=(8.6, 4.2))
ax.bar([i - 1.5 * w for i in x], answered, w, label="作答率")
ax.bar([i - 0.5 * w for i in x], coverage, w, label="引用覆盖率")
ax.bar([i + 0.5 * w for i in x], numeric, w, label="数值可核率")
ax.bar([i + 1.5 * w for i in x], zh, w, label="中文证据覆盖")

for i, v in enumerate(answered):
    ax.text(i - 1.5 * w, v + 0.02, f"{v:.2f}", ha="center", fontsize=6.5)
for i, v in enumerate(coverage):
    ax.text(i - 0.5 * w, v + 0.02, f"{v:.2f}", ha="center", fontsize=6.5)
for i, v in enumerate(numeric):
    ax.text(i + 0.5 * w, v + 0.02, f"{v:.2f}", ha="center", fontsize=6.5)
for i, v in enumerate(zh):
    ax.text(i + 1.5 * w, v + 0.02, f"{v:.2f}", ha="center", fontsize=6.5)

ax.set_xticks(list(x))
ax.set_xticklabels(labels)
ax.set_ylim(0, 1.15)
ax.set_ylabel("比例")
ax.set_title("回答质量评测（60 题，temperature=0，快速模式）")
ax.legend(ncol=4, fontsize=7.5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.02))
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(FIG / "fig_eval_metrics.png")
plt.close(fig)

# 图 2：接入中文指南前后（心血管题）
b = before["final"]["cardio"]
before_cov = b["cite_cov"]
before_numeric = b["numeric_ok"] / b["numeric_checked"]
before_answered = b["answered"] / b["n"]
after_cardio = a["cardio"]
after_cov = after_cardio["cite_cov"]
after_numeric = after_cardio["numeric_ok"] / after_cardio["numeric_checked"]
after_answered = after_cardio["answered"] / after_cardio["n"]

metrics = ["作答率", "引用覆盖率", "数值可核率"]
bvals = [before_answered, before_cov, before_numeric]
avals = [after_answered, after_cov, after_numeric]
x = range(len(metrics))
fig, ax = plt.subplots(figsize=(6.4, 3.8))
ax.bar([i - 0.2 for i in x], bvals, 0.38, label="扩充中文指南前（20 题）")
ax.bar([i + 0.2 for i in x], avals, 0.38, label="扩充后（60 题）")
for i, v in enumerate(bvals):
    ax.text(i - 0.2, v + 0.02, f"{v:.2f}", ha="center", fontsize=7)
for i, v in enumerate(avals):
    ax.text(i + 0.2, v + 0.02, f"{v:.2f}", ha="center", fontsize=7)
ax.set_xticks(list(x))
ax.set_xticklabels(metrics)
ax.set_ylim(0, 1.15)
ax.set_title("中文指南接入前 / 后（心血管题）")
ax.legend(fontsize=7.5, frameon=False)
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(FIG / "fig_eval_before_after.png")
plt.close(fig)

# 图 3：单题引用覆盖分布（心血管题）
rows = [r for r in after["runs"][0] if r["kind"] == "cardio" and "cite_coverage" in r]
cov = sorted(r["cite_coverage"] for r in rows)
fig, ax = plt.subplots(figsize=(7.2, 3.2))
ax.hist(cov, bins=[0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
        edgecolor="white", color="#4f8fb8")
ax.set_xlabel("单题引用覆盖率")
ax.set_ylabel("题数")
ax.set_title("引用覆盖率分布（心血管题，n=%d，均值 %.2f）" % (len(cov), sum(cov) / max(len(cov), 1)))
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(FIG / "fig_eval_coverage_dist.png")
plt.close(fig)

print("已生成：")
for p in sorted(FIG.glob("fig_eval_*.png")):
    print("  ", p.name, f"{p.stat().st_size/1024:.0f} KB")
