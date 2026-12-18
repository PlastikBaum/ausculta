"""把 experiment2/docs 下的 Markdown 设计文档转成一份展示用 PDF。

    python docs/build_pdf.py

做法：极简 Markdown → HTML（标题/表格/代码块/列表/引用/加粗/行内代码），
再用无头 Chrome 的 --print-to-pdf 输出 A4 PDF。不需要 pandoc 或 LaTeX。
"""
from __future__ import annotations

import html
import re
import subprocess
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent
OUT_PDF = DOCS / "system-design.pdf"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

FILES = [
    ("requirements.md", "需求依据与对照"),
    ("api.md", "API 设计"),
    ("session-storage.md", "会话存储与续接"),
    ("pages.md", "页面与信息架构"),
    ("decisions.md", "设计与参考来源"),
    ("implementation.md", "实现记录"),
    ("tasks.md", "分工任务单"),
]


def inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text


def md_to_html(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    in_code = False
    code_buf: list[str] = []
    list_open: str | None = None

    def close_list() -> None:
        nonlocal list_open
        if list_open:
            out.append(f"</{list_open}>")
            list_open = None

    while i < len(lines):
        line = lines[i]

        # 代码块
        if line.strip().startswith("```"):
            if in_code:
                out.append("<pre><code>" + html.escape("\n".join(code_buf)) + "</code></pre>")
                code_buf = []
                in_code = False
            else:
                close_list()
                in_code = True
            i += 1
            continue
        if in_code:
            code_buf.append(line)
            i += 1
            continue

        stripped = line.strip()

        # 空行
        if not stripped:
            close_list()
            i += 1
            continue

        # 分隔线
        if re.fullmatch(r"-{3,}", stripped):
            close_list()
            out.append("<hr>")
            i += 1
            continue

        # 标题
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            close_list()
            level = len(m.group(1))
            out.append(f"<h{level}>{inline(m.group(2))}</h{level}>")
            i += 1
            continue

        # 表格
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            close_list()
            header = [c.strip() for c in stripped.strip("|").split("|")]
            out.append("<table><thead><tr>")
            out.append("".join(f"<th>{inline(c)}</th>" for c in header))
            out.append("</tr></thead><tbody>")
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>")
                i += 1
            out.append("</tbody></table>")
            continue

        # 引用
        if stripped.startswith(">"):
            close_list()
            out.append(f"<blockquote>{inline(stripped.lstrip('> ').strip())}</blockquote>")
            i += 1
            continue

        # 有序列表
        m = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if m:
            if list_open != "ol":
                close_list()
                out.append("<ol>")
                list_open = "ol"
            out.append(f"<li>{inline(m.group(2))}</li>")
            i += 1
            continue

        # 无序列表
        if re.match(r"^[-*]\s+", stripped):
            if list_open != "ul":
                close_list()
                out.append("<ul>")
                list_open = "ul"
            out.append(f"<li>{inline(re.sub(r'^[-*]\\s+', '', stripped))}</li>")
            i += 1
            continue

        # 普通段落
        close_list()
        out.append(f"<p>{inline(stripped)}</p>")
        i += 1

    if in_code and code_buf:
        out.append("<pre><code>" + html.escape("\n".join(code_buf)) + "</code></pre>")
    close_list()
    return "\n".join(out)


CSS = """
@page { size: A4; margin: 18mm 16mm 16mm 16mm; }
body {
  font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
  font-size: 10.5pt; line-height: 1.65; color: #1f2933;
}
.cover { text-align: center; page-break-after: always; padding-top: 70mm; }
.cover h1 { font-size: 26pt; margin: 0 0 8mm; letter-spacing: 2px; }
.cover .sub { font-size: 13pt; color: #5c6b80; margin-bottom: 4mm; }
.cover .meta { font-size: 11pt; color: #5c6b80; line-height: 2.1; margin-top: 40mm; }
.cover .rule { width: 60mm; height: 3px; background: #2a7f9e; margin: 6mm auto; }
.toc { page-break-after: always; }
.toc h2 { border: none; }
.toc ol { font-size: 11pt; line-height: 2; }
.doc-title {
  font-size: 15pt; color: #2a7f9e; border-bottom: 2px solid #2a7f9e;
  padding-bottom: 3mm; margin: 0 0 6mm; page-break-before: always;
}
h1 { font-size: 15pt; margin: 6mm 0 3mm; }
h2 { font-size: 13pt; margin: 6mm 0 3mm; color: #111827; border-bottom: 1px solid #e3e9f0; padding-bottom: 1.5mm; }
h3 { font-size: 11.5pt; margin: 5mm 0 2mm; color: #2a7f9e; }
h4 { font-size: 11pt; margin: 4mm 0 2mm; }
p { margin: 2mm 0; }
table { border-collapse: collapse; width: 100%; margin: 3mm 0 4mm; font-size: 9.5pt; page-break-inside: avoid; }
th, td { border: 1px solid #d7dee8; padding: 3px 6px; text-align: left; vertical-align: top; }
th { background: #eef4f8; font-weight: 600; }
tr:nth-child(even) td { background: #fafcfe; }
code { font-family: Consolas, "Courier New", monospace; font-size: 9pt; background: #f2f5f9; padding: 1px 3px; border-radius: 2px; }
pre { background: #f6f8fb; border: 1px solid #e3e9f0; border-radius: 3px; padding: 6px 8px; overflow-x: auto; page-break-inside: avoid; }
pre code { background: none; padding: 0; font-size: 8.6pt; line-height: 1.5; }
blockquote { margin: 3mm 0; padding: 2mm 4mm; background: #f4f9fb; border-left: 3px solid #2a7f9e; color: #3a4a5c; }
ul, ol { margin: 2mm 0 2mm 6mm; }
li { margin: 1mm 0; }
hr { border: none; border-top: 1px solid #e3e9f0; margin: 5mm 0; }
"""


def build_html() -> str:
    parts = [
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>",
        f"<style>{CSS}</style></head><body>",
        "<div class='cover'>",
        "<h1>心血管临床决策辅助问答系统</h1>",
        "<div class='sub'>系统设计文档</div>",
        "<div class='rule'></div>",
        "<div class='sub'>API · 会话存储 · 设计决策</div>",
        "<div class='meta'>医学大数据分析 · 实验二<br>",
        "第 21 组<br>2026 年 11 月</div>",
        "</div>",
        "<div class='toc'><h2>目录</h2><ol>",
    ]
    for _, title in FILES:
        parts.append(f"<li>{title}</li>")
    parts.append("</ol></div>")

    for name, title in FILES:
        path = DOCS / name
        if not path.exists():
            continue
        parts.append(f"<div class='doc-title'>{title}</div>")
        parts.append(md_to_html(path.read_text(encoding="utf-8")))
    parts.append("</body></html>")
    return "\n".join(parts)


def main() -> int:
    if not Path(CHROME).exists():
        print("找不到 Chrome：", CHROME, file=sys.stderr)
        return 2
    html_path = DOCS / "_build.html"
    html_path.write_text(build_html(), encoding="utf-8")

    if OUT_PDF.exists():
        OUT_PDF.unlink()
    cmd = [
        CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
        f"--print-to-pdf={OUT_PDF}", "--virtual-time-budget=8000",
        html_path.resolve().as_uri(),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not OUT_PDF.exists():
        print("生成失败：", result.stderr[-600:], file=sys.stderr)
        return 1
    print(f"PDF：{OUT_PDF}  {OUT_PDF.stat().st_size/1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
