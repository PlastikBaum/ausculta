"""实验一风险模型的调用层：从问句里抽特征槽，调 predict_cli 得风险分。

设计原则：
- 只输出概率与分层，不下诊断结论；
- 特征不全时不猜、不填充，显式返回 missing_slots；
- 子进程调用，失败不影响主问答链路。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXP1 = ROOT.parent / "experiment1"
PREDICT_CLI = EXP1 / "src" / "predict_cli.py"
MODEL_INDEX = EXP1 / "models" / "model_index.json"

REQUIRED = ("age", "BMI", "sysBP", "diaBP", "totChol", "glucose", "heartRate")

_NUM = r"(\d+(?:\.\d+)?)"


def _search(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


def parse_slots(question: str) -> dict:
    """从自由文本里抽患者特征。抽不到的不填默认值。"""
    slots: dict = {}

    age = _search(r"(\d{1,3})\s*岁", question)
    if age is None:
        age = _search(r"年龄\s*[:：]?\s*(\d{1,3})", question)
    if age is not None:
        slots["age"] = age

    if re.search(r"男性|男，|男患者|男患", question):
        slots["gender"] = "Male"
    elif re.search(r"女性|女，|女患者|女患", question):
        slots["gender"] = "Female"

    bp = re.search(rf"血压\s*[:：]?\s*{_NUM}\s*/\s*{_NUM}", question)
    if bp:
        slots["sysBP"] = float(bp.group(1))
        slots["diaBP"] = float(bp.group(2))

    bmi = _search(r"BMI\s*[:：]?\s*(\d+(?:\.\d+)?)", question, )
    if bmi is None:
        bmi = _search(r"体重指数\s*[:：]?\s*(\d+(?:\.\d+)?)", question)
    if bmi is not None:
        slots["BMI"] = bmi

    chol = _search(r"(?:总胆固醇|胆固醇|TC)\s*[:：]?\s*(\d+(?:\.\d+)?)", question)
    if chol is not None:
        slots["totChol"] = chol

    glucose = _search(r"(?:空腹血糖|血糖|血糖值)\s*[:：]?\s*(\d+(?:\.\d+)?)", question)
    if glucose is not None:
        slots["glucose"] = glucose

    hr = _search(r"(?:心率)\s*[:：]?\s*(\d{2,3})", question)
    if hr is not None:
        slots["heartRate"] = hr

    if re.search(r"吸烟|抽烟|烟龄", question):
        slots["currentSmoker"] = "Yes"
        cigs = _search(r"每日\s*(\d+)\s*支", question) or _search(r"(\d+)\s*支/日", question)
        if cigs is not None:
            slots["cigsPerDay"] = cigs
    elif re.search(r"不吸烟|无吸烟|戒烟", question):
        slots["currentSmoker"] = "No"

    if re.search(r"高血压", question):
        slots["prevalentHyp"] = "Yes"
    if re.search(r"糖尿病", question):
        slots["diabetes"] = "Yes"
    if re.search(r"卒中|中风|脑梗", question):
        slots["prevalentStroke"] = "Yes"
    if re.search(r"降压药|服用降压", question):
        slots["BPMeds"] = "Yes"

    return slots


def predict(question: str, timeout: int = 25) -> dict:
    """返回 {prob, band, triggered, source, missing_slots, model}。"""
    slots = parse_slots(question)
    missing = [k for k in REQUIRED if k not in slots]

    base = {
        "prob": None,
        "band": None,
        "triggered": False,
        "source": "exp1/random_forest",
        "missing_slots": missing,
        "model": "random_forest",
        "slots": slots,
    }

    if missing:
        return base
    if not PREDICT_CLI.exists():
        base["reason"] = "experiment1 predict_cli.py 不存在"
        return base

    try:
        proc = subprocess.run(
            [sys.executable, str(PREDICT_CLI)],
            input=json.dumps(slots, ensure_ascii=False).encode("utf-8"),
            capture_output=True, timeout=timeout, check=False,
        )
        if proc.returncode != 0:
            base["reason"] = proc.stderr.decode("utf-8", "ignore")[:200]
            return base
        data = json.loads(proc.stdout.decode("utf-8"))
        result = data.get("result") or {}
        prob = (result.get("risk") or {}).get("random_forest")
        band = (result.get("band") or {}).get("random_forest")
        if prob is None:
            base["reason"] = "模型未返回概率"
            return base
        base.update({
            "prob": round(float(prob), 4),
            "band": band,
            "triggered": True,
            "derived": result.get("derived") or {},
            "thresholds": result.get("thresholds") or {},
        })
        return base
    except Exception as exc:  # noqa: BLE001
        base["reason"] = f"{type(exc).__name__}: {exc}"
        return base


def to_prompt_line(risk: dict) -> str:
    """转成给 LLM 的一行证据（不足时明确说明缺哪些特征）。"""
    if risk.get("triggered"):
        return (f"风险模型（实验一随机森林，10 年冠心病）：p={risk['prob']:.3f}，"
                f"分层={risk['band']}（阈值见模型索引，仅作分层提示）")
    missing = "、".join(risk.get("missing_slots") or [])
    if missing:
        return f"风险模型：缺少必要特征（{missing}），本次不输出风险评分"
    return "风险模型：本次未触发"
