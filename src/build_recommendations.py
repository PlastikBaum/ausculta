"""通用 NICE 抽取：自动识别页眉页脚，支持多份指南。

用法：python src/build_recommendations.py
配置在 FILES 里，路径换成实际的 PDF 即可。
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

ROOT = Path(r"D:\学习资料\实验课\大数据分析\experiment2")
OUT = ROOT / "data" / "processed" / "recommendations.jsonl"

FILES = [
    (r"E:\Downloads\chronic-heart-failure-in-adults-diagnosis-and-management-pdf-66141541311685.pdf",
     "NICE NG106 慢性心力衰竭", "heart failure"),
    (r"E:\Downloads\hypertension-in-adults-diagnosis-and-management-pdf-66141722710213.pdf",
     "NICE NG136 成人高血压", "hypertension"),
    (r"E:\Downloads\stable-angina-management-pdf-35109453262021.pdf",
     "NICE CG126 稳定型心绞痛", "stable angina"),
    (r"E:\Downloads\atrial-fibrillation-diagnosis-and-management-pdf-66142085507269.pdf",
     "NICE 房颤诊断与管理", "atrial fibrillation"),
    (r"E:\Downloads\cardiovascular-disease-risk-assessment-and-reduction-including-lipid-modification-pdf-66143902851781.pdf",
     "NICE NG238 血脂与心血管风险", "lipids"),
    (r"E:\Downloads\acute-coronary-syndromes-pdf-66142023361477.pdf",
     "NICE 急性冠脉综合征", "acute coronary syndrome"),
    (r"E:\Downloads\chronic-kidney-disease-assessment-and-management-pdf-66143713055173.pdf",
     "NICE 慢性肾病", "chronic kidney disease"),
]

NUM = re.compile(r"^\d+\.\d+(\.\d+)?$")
SECTION = re.compile(r"^(\d+\.\d+)\s+([A-Z][^\u2026]{3,90})\s*$")
YEAR = re.compile(r"\[((?:[A-Z][a-z]+\s+)?(?:19|20)\d{2})(?:,\s*(?:amended|updated)\s+(?:[A-Z][a-z]+\s+)?((?:19|20)\d{2}))?\]")
STRONG = re.compile(r"^(Offer|Do not offer|Start|Stop|Refer|Prescribe|Replace)\b", re.I)
COND = re.compile(r"^(Consider|Do not consider|Discuss|Review|Measure|Monitor|Assess|Advise|"
                  r"Ask|Arrange|Provide|Ensure|Check|Be aware|Do not routinely|Support|Give)\b", re.I)


def noise_rule(doc_title_words: list[str]):
    base = ("© NICE", "All rights reserved", "Page ", "www.nice.org.uk",
            "Published:", "Last updated:", "conditions#notice", "NICE guideline")

    def is_noise(line: str) -> bool:
        if line.startswith(base):
            return True
        low = line.lower()
        return any(word and word.lower() in low for word in doc_title_words) and len(line) < 90

    return is_noise


def parse(path: Path, source: str, topic: str) -> list[dict]:
    doc = pymupdf.open(path)
    lines = []
    for page in doc:
        lines.extend(page.get_text("text").split("\n"))

    # 用前几行拼出文档标题，用于过滤页眉
    head = [l.strip() for l in lines[:14] if l.strip()]
    title_words = []
    for line in head:
        if line.startswith(("NICE", "Published", "Last updated", "www.")) or "©" in line:
            break
        if len(line) > 8:
            title_words.append(line)
    is_noise = noise_rule(title_words[:2])

    items: list[dict] = []
    section = ""
    number = ""
    buf: list[str] = []

    def flush() -> None:
        nonlocal buf, number
        if not buf or not number:
            buf, number = [], ""
            return
        text = re.sub(r"\s+", " ", " ".join(buf)).strip()
        m = YEAR.search(text)
        year = m.group(1) if m else None
        amended = m.group(2) if m else None
        text = YEAR.sub("", text).strip()
        if len(text) >= 40:
            if STRONG.match(text):
                strength = "strong"
            elif COND.match(text):
                strength = "conditional"
            else:
                strength = "recommendation"
            items.append({
                "source": source, "topic": topic, "section": section, "number": number,
                "recommendation": text, "strength": strength,
                "evidence_year": year, "amended": amended, "license": "OGL",
            })
        buf, number = [], ""

    for raw in lines:
        line = raw.strip()
        if not line or is_noise(line):
            continue
        if NUM.match(line):
            flush()
            number = line
            continue
        sec = SECTION.match(line)
        if sec:
            flush()
            section = f"{sec.group(1)} {sec.group(2).strip()}"
            continue
        if number:
            buf.append(line)
    flush()
    return items


def main() -> int:
    all_items: list[dict] = []
    for raw_path, source, topic in FILES:
        path = Path(raw_path)
        if not path.exists():
            print(f"跳过（不存在）: {path.name}")
            continue
        items = parse(path, source, topic)
        print(f"{source}: {len(items)} 条  "
              f"强度={dict(Counter(i['strength'] for i in items))}")
        all_items.extend(items)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for item in all_items:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    by_topic = Counter(i["topic"] for i in all_items)
    print(f"\n合计 {len(all_items)} 条，写入 {OUT.name}")
    print("按主题:", dict(by_topic))
    print("\n样例：")
    for item in all_items[:3] + all_items[-3:]:
        print(f"  [{item['number']}] {item['strength']:13s} {item['recommendation'][:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
