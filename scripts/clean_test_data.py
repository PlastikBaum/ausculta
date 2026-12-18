"""清理测试与重复会话（可重复执行）。

规则：
  1. 标题以 [test] 开头、或为「自动化测试会话 / 新对话 / New chat」→ 删除
  2. 0 轮的会话 → 删除
  3. 同标题多条 → 保留轮次最多、最近活跃的一条
  4. owner_id 为空的访客残留 → 删除（正常不会落库）

用法：
  python scripts/clean_test_data.py           # 实际删除
  python scripts/clean_test_data.py --dry-run # 只看会删什么
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "app.db"

TEST_TITLES = ("自动化测试会话", "新对话", "New chat")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not DB.exists():
        print("数据库不存在，跳过")
        return 0

    if not args.dry_run:
        backup = DB.with_suffix(".db.bak")
        shutil.copy2(DB, backup)

    conn = sqlite3.connect(DB)
    rows = conn.execute(
        "SELECT id, owner_id, title, turn_count, last_active FROM sessions ORDER BY last_active DESC"
    ).fetchall()

    drop: list[tuple[str, str]] = []
    seen: dict[str, tuple[str, int]] = {}
    for sid, owner, title, turns, last in rows:
        title = (title or "").strip()
        if owner == "":
            drop.append((sid, "访客残留"))
        elif turns == 0:
            drop.append((sid, "空会话"))
        elif title.startswith("[test]") or title in TEST_TITLES:
            drop.append((sid, "测试会话"))
        elif title in seen:
            keep_id, keep_turns = seen[title]
            if turns > keep_turns:
                drop.append((keep_id, "重复（保留轮次更多者）"))
                seen[title] = (sid, turns)
            else:
                drop.append((sid, "重复"))
        else:
            seen[title] = (sid, turns)

    for sid, reason in drop:
        print(f"{'would delete' if args.dry_run else 'delete'}  {reason:18s} {sid[:16]}")
        if not args.dry_run:
            conn.execute("DELETE FROM events WHERE session_id = ?", (sid,))
            conn.execute("DELETE FROM sessions WHERE id = ?", (sid,))
    if not args.dry_run:
        conn.commit()

    left = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    print(f"\n{'预计' if args.dry_run else '已'}删除 {len(drop)} 条，剩余 {left} 条")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
