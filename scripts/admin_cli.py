#!/usr/bin/env python3
"""Ausculta 管理命令行：不打开网页也能完成账号与审计操作。

用法（Windows / Linux / macOS 通用，Python 3.9+，无第三方依赖）：

    python scripts/admin_cli.py --base http://localhost:8090 login admin Admin@1234
    python scripts/admin_cli.py users
    python scripts/admin_cli.py create-user --id zhangws --name 张医生 --password Clinic2026
    python scripts/admin_cli.py reset-password <user-id>
    python scripts/admin_cli.py disable <user-id>
    python scripts/admin_cli.py enable <user-id>
    python scripts/admin_cli.py audit --limit 20
    python scripts/admin_cli.py stats
    python scripts/admin_cli.py change-password --old Admin@1234 --new Clinic2026

登录态保存在用户目录的 .ausculta_cli.json（只存会话 cookie，不存密码）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

SESSION_FILE = Path.home() / ".ausculta_cli.json"


def api(method: str, path: str, base: str, body: dict | None = None,
        cookie: str | None = None) -> tuple[int, dict | str]:
    url = base.rstrip("/") + "/api/v1" + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "ignore")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "ignore")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


def load_cookie() -> str | None:
    if SESSION_FILE.exists():
        try:
            return json.loads(SESSION_FILE.read_text(encoding="utf-8")).get("cookie")
        except Exception:  # noqa: BLE001
            return None
    return None


def save_cookie(cookie: str) -> None:
    SESSION_FILE.write_text(json.dumps({"cookie": cookie}), encoding="utf-8")


def cmd_login(args) -> int:
    status, data = api("POST", "/auth/login", args.base,
                       {"employee_no": args.user, "password": args.password, "remember": True})
    if status != 200:
        print("登录失败:", data)
        return 1
    # 取 Set-Cookie 里的 sid
    url = args.base.rstrip("/") + "/api/v1/auth/login"
    req = urllib.request.Request(url, data=json.dumps(
        {"employee_no": args.user, "password": args.password, "remember": True}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        cookie = resp.headers.get("Set-Cookie", "").split(";")[0]
    save_cookie(cookie)
    print("已登录:", data.get("user", {}).get("employee_no"), "角色:", data.get("user", {}).get("role"))
    return 0


def require_cookie() -> str:
    cookie = load_cookie()
    if not cookie:
        print("尚未登录，请先执行 login 子命令")
        sys.exit(1)
    return cookie


def cmd_users(args) -> int:
    status, data = api("GET", "/users", args.base, cookie=require_cookie())
    if status != 200:
        print("失败:", data)
        return 1
    for u in data.get("items", []):
        flag = " [已停用]" if u.get("disabled") else ""
        print(f"{u.get('id',''):16s} {u.get('employee_no',''):16s} {u.get('name',''):10s} "
              f"{u.get('role',''):10s}{flag}")
    return 0


def cmd_create_user(args) -> int:
    status, data = api("POST", "/users", args.base,
                       {"employee_no": args.id, "name": args.name, "password": args.password,
                        "role": args.role}, cookie=require_cookie())
    print("创建成功:" if status in (200, 201) else "创建失败:", data)
    return 0 if status in (200, 201) else 1


def cmd_reset_password(args) -> int:
    status, data = api("POST", f"/users/{args.user_id}/reset-password", args.base, {}, cookie=require_cookie())
    print("已重置，新密码（仅显示一次）:" if status == 200 else "失败:", data)
    return 0 if status == 200 else 1


def cmd_disable(args, disabled: bool) -> int:
    status, data = api("POST", f"/users/{args.user_id}/disable", args.base,
                       {"disabled": disabled}, cookie=require_cookie())
    print("已停用" if disabled and status == 200 else ("已启用" if status == 200 else f"失败: {data}"))
    return 0 if status == 200 else 1


def cmd_audit(args) -> int:
    status, data = api("GET", f"/audit?limit={args.limit}", args.base, cookie=require_cookie())
    if status != 200:
        print("失败:", data)
        return 1
    for row in data.get("items", []):
        print(f"{row.get('ts','')}  {row.get('actor','')}  {row.get('action','')}  "
              f"{row.get('target','')}  {row.get('result','')}")
    return 0


def cmd_stats(args) -> int:
    status, data = api("GET", "/stats", args.base, cookie=require_cookie())
    print(json.dumps(data, ensure_ascii=False, indent=2) if status == 200 else data)
    return 0 if status == 200 else 1


def cmd_change_password(args) -> int:
    status, data = api("POST", "/auth/password", args.base,
                       {"old_password": args.old, "new_password": args.new}, cookie=require_cookie())
    print("密码已修改" if status == 200 else f"失败: {data}")
    return 0 if status == 200 else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ausculta 管理命令行")
    p.add_argument("--base", default=os.environ.get("AUSCULTA_BASE", "http://localhost:8090"))
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("login", help="管理员登录并保存会话")
    s.add_argument("user")
    s.add_argument("password")
    s.set_defaults(func=cmd_login)

    sub.add_parser("users", help="列出账号").set_defaults(func=cmd_users)

    s = sub.add_parser("create-user", help="创建账号")
    s.add_argument("--id", required=True)
    s.add_argument("--name", default="")
    s.add_argument("--password", required=True)
    s.add_argument("--role", default="clinician", choices=["clinician", "admin", "pharmacist"])
    s.set_defaults(func=cmd_create_user)

    s = sub.add_parser("reset-password", help="重置某账号密码")
    s.add_argument("user_id")
    s.set_defaults(func=cmd_reset_password)

    s = sub.add_parser("disable", help="停用账号")
    s.add_argument("user_id")
    s.set_defaults(func=lambda a: cmd_disable(a, True))

    s = sub.add_parser("enable", help="启用账号")
    s.add_argument("user_id")
    s.set_defaults(func=lambda a: cmd_disable(a, False))

    s = sub.add_parser("audit", help="查看审计记录")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_audit)

    sub.add_parser("stats", help="查看运行统计").set_defaults(func=cmd_stats)

    s = sub.add_parser("change-password", help="修改当前账号密码")
    s.add_argument("--old", required=True)
    s.add_argument("--new", required=True)
    s.set_defaults(func=cmd_change_password)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
