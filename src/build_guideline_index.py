"""把指南 PDF 切成可检索片段，标注来源与推荐等级。

用法：
    python src/build_guideline_index.py
输入：data/raw/guidelines/*.pdf
输出：data/processed/guidelines.jsonl
    {"id":"g_0001","source":"2024 ESC 高血压指南","section":"3.1 治疗目标",
     "text":"...","level":"I/A"}
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "guidelines"
OUT = ROOT / "data" / "processed" / "guidelines_pdf.jsonl"

CHUNK_CHARS = 520
# 形如 "I A"、"IIa B"、"Class I, Level A"、"推荐等级 I，证据等级 A"
LEVEL_RE = re.compile(r"\b(I{1,3}a?|IIa|IIb)\s*[,，]?\s*(A|B|C)\b")
SECTION_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)\s+([A-Z\u4e00-\u9fa5][^\n]{2,40})$")


def clean(text: str) -> str:
    text = text.replace("\u00ad", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def chunk_pdf(path: Path) -> list[dict]:
    doc = pymupdf.open(path)
    title = path.stem
    chunks: list[dict] = []
    section = ""
    buf: list[str] = []

    def flush() -> None:
        if not buf:
            return
        text = clean(" ".join(buf))
        if len(text) < 80:
            buf.clear()
            return
        level = ""
        m = LEVEL_RE.search(text)
        if m:
            level = f"{m.group(1)}/{m.group(2)}"
        chunks.append({"source": title, "section": section, "text": text[:1200], "level": level})
        buf.clear()

    for page in doc:
        for line in page.get_text().splitlines():
            s = line.strip()
            if not s:
                continue
            sm = SECTION_RE.match(s)
            if sm:
                flush()
                section = f"{sm.group(1)} {sm.group(2)}"
                continue
            buf.append(s)
            if sum(len(x) for x in buf) >= CHUNK_CHARS:
                flush()
    flush()
    return chunks


def main() -> int:
    if not RAW.exists() or not any(RAW.glob("*.pdf")):
        print(f"没有找到指南 PDF：{RAW}")
        print("把 ESC/AHA/中国指南的 PDF 放进去，再运行本脚本。")
        return 2

    all_chunks: list[dict] = []
    for pdf in sorted(RAW.glob("*.pdf")):
        got = chunk_pdf(pdf)
        print(f"  {pdf.name}: {len(got)} 段")
        all_chunks.extend(got)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as fh:
        for i, ch in enumerate(all_chunks, 1):
            fh.write(json.dumps({"id": f"g_{i:05d}", **ch}, ensure_ascii=False) + "\n")
    print(f"已写入 {OUT}，共 {len(all_chunks)} 段")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
