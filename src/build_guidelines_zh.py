"""构建中文指南语料（第二轮）：高血压两份 + 房颤 2023 + 血脂 2023 + 心衰 2024。

输出 data/processed/guidelines_zh.jsonl
字段: id, source, year, topic, section, text, license
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(r"D:\学习资料\实验课\大数据分析\experiment2")
RAW = ROOT / "data" / "raw" / "guidelines"
OUT = ROOT / "data" / "processed" / "guidelines_zh.jsonl"

# (文件名, 来源名, 年份, 主题, 类型)
FILES = [
    ("国家基层高血压防治管理指南 2020版.pdf", "国家基层高血压防治管理指南 2020版", "2020", "hypertension", "pdf"),
    ("20150418172824476476.pdf", "中国高血压防治指南 2010", "2010", "hypertension", "pdf"),
    ("AF_2023_chinaguide.pdf", "心房颤动诊断和治疗中国指南 2023", "2023", "atrial fibrillation", "pdf"),
    ("CN_lipids_2023.pdf", "中国血脂管理指南 2023", "2023", "lipids", "pdf"),
    ("HF_2024_part1.html", "中国心力衰竭诊断和治疗指南 2024", "2024", "heart failure", "html"),
    ("HF_2024_part2.html", "中国心力衰竭诊断和治疗指南 2024", "2024", "heart failure", "html"),
]

NOISE = ("......", "…………", "国家基本公共卫生服务项目", "E-Mail", "官方网址", "地址：",
         "更多", "当前位置", "指南与共识", "English", "详细介绍", "心血管病学分会", "发布时间",
         "是隶属于", "本文刊于", "CSC第十二届", "辽宁省医学会")
HEADING = re.compile(r"^(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十]+[章节]|\d+(?:\.\d+)*\s*[^\d])")


def cjk_ratio(s: str) -> float:
    return len(re.findall(r"[\u4e00-\u9fff]", s)) / max(len(s), 1)


def lines_from_pdf(path: Path) -> list[str]:
    doc = pymupdf.open(path)
    out: list[str] = []
    for page in doc:
        for raw in page.get_text("text").split("\n"):
            line = raw.strip()
            if not line or line.startswith(NOISE) or "...." in line:
                continue
            if cjk_ratio(line) < 0.35:
                continue
            out.append(line)
    return out


def lines_from_html(path: Path) -> list[str]:
    html = path.read_text(encoding="utf-8", errors="ignore")
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    plain = re.sub(r"<[^>]+>", "\n", html)
    out: list[str] = []
    for raw in plain.split("\n"):
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or len(line) < 2 or any(k in line for k in NOISE):
            continue
        if "-->" in line or line in ("（上）", "（下）"):
            continue
        # 导航/页脚多为无标点的短片段，正文要么有标点，要么够长
        if len(line) < 20 and not re.search(r"[。，；：（）]", line) and not HEADING.match(line):
            continue
        if cjk_ratio(line) < 0.35:
            continue
        out.append(line)
    return out


def chunk(lines: list[str], source: str, year: str, topic: str) -> list[dict]:
    sections: list[dict] = []
    section = "总则"
    buf: list[str] = []

    def flush() -> None:
        text = "".join(buf).strip()
        if len(text) >= 40:
            sections.append({"source": source, "year": year, "topic": topic,
                             "section": section, "text": text})

    for line in lines:
        if HEADING.match(line) and len(line) <= 40:
            flush()
            section = line
            buf = []
            continue
        buf.append(line)
        if sum(len(x) for x in buf) >= 320:
            flush()
            buf = []
    flush()
    return sections


def main() -> int:
    rows: list[dict] = []
    for fname, source, year, topic, kind in FILES:
        path = RAW / fname
        if not path.exists():
            print("跳过（不存在）:", fname)
            continue
        lines = lines_from_pdf(path) if kind == "pdf" else lines_from_html(path)
        chunks = chunk(lines, source, year, topic)
        for c in chunks:
            c["license"] = "仅本地研读（非开放许可）"
        rows.extend(chunks)
        print(f"{source:30s} {kind}  行={len(lines):5d}  段={len(chunks):3d}")

    for i, r in enumerate(rows, 1):
        r["id"] = f"zh-{i:04d}"

    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")

    by_topic: dict[str, int] = {}
    for r in rows:
        by_topic[r["topic"]] = by_topic.get(r["topic"], 0) + 1
    print(f"\n合计 {len(rows)} 段 → {OUT.name}")
    print("按主题:", by_topic)

    # 打印同一主题的样例，便于人工抽查
    for topic in ("atrial fibrillation", "lipids", "heart failure"):
        sample = next((r for r in rows if r["topic"] == topic), None)
        if sample:
            print(f"\n[{topic}] {sample['section'][:24]}")
            print("   ", sample["text"][:100])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
