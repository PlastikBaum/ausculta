"""端到端功能与压力测试：认证、会话 CRUD、问答、长对话、并发。

用法：
    python tests/test_e2e.py            # 默认 http://localhost:8090
    python tests/test_e2e.py --base http://localhost:8090 --long-turns 14

注意：问答接口有 10 次/分钟的限流，脚本会自动等待，全程约 3 分钟。
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import statistics
import threading
import time
import urllib.error
import urllib.request

RESULTS: list[tuple[str, bool, str]] = []
CREATED: list[str] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))


class Client:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, method: str, path: str, body: dict | None = None, timeout: int = 120):
        url = f"{self.base}{path}"
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req, timeout=timeout) as resp:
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

    def login(self, no: str, pwd: str, remember: bool = True):
        return self.request("POST", "/api/v1/auth/login",
                            {"employee_no": no, "password": pwd, "remember": remember})


def test_auth(c: Client, no: str, pwd: str) -> None:
    status, body = c.login(no, "wrong-password")
    record("登录失败返回 401", status == 401 and body.get("error", {}).get("code") == "AUTH_FAILED",
           f"status={status}")

    status, body = c.login(no, pwd, remember=True)
    ok = status == 200 and body.get("user", {}).get("employee_no") == no
    record("登录成功（记住我）", ok, f"status={status}")

    status, body = c.request("GET", "/api/v1/auth/me")
    record("凭 cookie 获取当前用户", status == 200 and body.get("user", {}).get("employee_no") == no,
           f"expires_in={body.get('expires_in')}")

    status, _ = c.request("POST", "/api/v1/auth/logout")
    record("登出返回 200", status == 200, f"status={status}")

    status, _ = c.request("GET", "/api/v1/auth/me")
    record("登出后 /auth/me 返回 401", status == 401, f"status={status}")

    status, _ = c.login(no, pwd, remember=False)
    if status == 200:
        _, me = c.request("GET", "/api/v1/auth/me")
        ttl = me.get("expires_in") or 0
    else:
        ttl = -1
    record("不记住我时有效期 ≤ 8 小时", 0 < ttl <= 8 * 3600 + 60, f"ttl={ttl}")


def test_sessions(c: Client) -> str | None:
    status, body = c.request("POST", "/api/v1/sessions", {})
    if isinstance(body, dict) and body.get("id"):
        CREATED.append(body["id"])
    sid = body.get("id") if isinstance(body, dict) else None
    record("新建会话", status == 201 and bool(sid), f"id={sid}")
    if not sid:
        return None

    status, body = c.request("GET", "/api/v1/sessions")
    ids = [s["id"] for s in body.get("items", [])]
    record("会话列表包含新会话", status == 200 and sid in ids, f"count={len(ids)}")

    status, _ = c.request("PATCH", f"/api/v1/sessions/{sid}", {"title": "[test] 会话 CRUD"})
    record("重命名会话", status == 200, f"status={status}")

    status, body = c.request("GET", "/api/v1/sessions")
    title = next((s["title"] for s in body.get("items", []) if s["id"] == sid), "")
    record("重命名已生效", title == "[test] 会话 CRUD", f"title={title}")

    status, body = c.request("GET", f"/api/v1/sessions/{sid}/events")
    real = [e for e in body.get("events", []) if e.get("type") != "session"]
    record("新会话无问答事件", status == 200 and len(real) == 0, f"非元数据事件={len(real)}")

    return sid


def test_ask(c: Client, sid: str) -> None:
    status, body = c.request("POST", f"/api/v1/sessions/{sid}/ask",
                             {"question": "高血压有哪些并发症？", "deid_confirmed": True})
    ok = status == 200 and len(body.get("result", {}).get("citations", [])) > 0
    record("问答返回引用", ok, f"citations={len(body.get('result', {}).get('citations', []))}")

    status, body = c.request("POST", "/api/v1/sessions/%s/ask/stream" % sid,
                             {"question": "心力衰竭有哪些表现？", "deid_confirmed": True})
    record("流式接口返回 200", status == 200, f"status={status}")

    status, body = c.request("POST", "/api/v1/ask",
                             {"question": "患者电话 13800138000，高血压怎么处理？"})
    code = body.get("error", {}).get("code") if isinstance(body, dict) else None
    record("未确认脱敏时返回 422", status == 422 and code == "DEID_REQUIRED", f"status={status} code={code}")

    status, body = c.request("POST", "/api/v1/ask",
                             {"question": "患者电话 13800138000，高血压怎么处理？", "deid_confirmed": True})
    answer = (body.get("answer") or "") if isinstance(body, dict) else ""
    record("确认后脱敏提交成功", status == 200, f"status={status}")
    record("回答中不含原始手机号", "13800138000" not in answer, f"len={len(answer)}")


def test_long_conversation(c: Client, turns: int = 14) -> None:
    """c 必须是已登录客户端：摘要由服务端在登录会话上生成。"""
    status, body = c.request("POST", "/api/v1/sessions", {})
    if isinstance(body, dict) and body.get("id"):
        CREATED.append(body["id"])
    sid = body.get("id")
    if not sid:
        record("长对话：建会话", False, "无法创建")
        return

    questions = [
        "高血压有哪些并发症？", "那怎么治疗？", "用药有什么需要注意的？",
        "心力衰竭有哪些表现？", "病因是什么？", "心房颤动有什么症状？",
        "冠心病怎么诊断？", "心肌梗死的危险因素？", "糖尿病有什么并发症？",
        "心绞痛怎么缓解？", "他汀有什么作用？", "阿司匹林怎么用？",
        "高血压急症怎么处理？", "肺水肿的表现？",
    ]

    sent = 0
    limited = 0
    for i, q in enumerate(questions[:turns], 1):
        status, body = c.request("POST", f"/api/v1/sessions/{sid}/ask",
                                 {"question": q, "deid_confirmed": True})
        if status == 200:
            sent += 1
        elif status == 429:
            limited += 1
            time.sleep(61)  # 等限流窗口
            status, body = c.request("POST", f"/api/v1/sessions/{sid}/ask",
                                     {"question": q, "deid_confirmed": True})
            if status == 200:
                sent += 1
        time.sleep(0.5)

    status, body = c.request("GET", f"/api/v1/sessions/{sid}/events")
    if status != 200:
        record("长对话读取事件", False, f"status={status} body={str(body)[:80]}")
        return
    events = body.get("events", [])
    types = {}
    for ev in events:
        types[ev["type"]] = types.get(ev["type"], 0) + 1

    record("长对话全部成功", sent == turns and limited >= 0, f"sent={sent}/{turns} 触发限流={limited}")
    record("事件按序追加", types.get("user", 0) == turns and types.get("assistant", 0) == turns,
           f"user={types.get('user')} assistant={types.get('assistant')}")
    expected = turns // 6
    record("每隔 6 轮生成摘要", types.get("summary", 0) >= expected, f"summary={types.get('summary')} 期望≥{expected}")
    # 上下文是否被带进后续轮次：问一个指代句，看能否解析出实体
    time.sleep(61)  # 等限流窗口，避免被 429 挡住
    status, body = c.request("POST", f"/api/v1/sessions/{sid}/ask",
                             {"question": "那它的预后如何？", "deid_confirmed": True})
    result = body.get("result", {}) if isinstance(body, dict) else {}
    rewrite = result.get("meta", {}).get("rewritten_query")
    record("多轮后仍能解析指代", status == 200 and bool(rewrite), f"rewrite={rewrite}")


def test_concurrency(base: str, n: int = 10) -> None:
    lock = threading.Lock()
    statuses: list[int] = []
    latencies: list[float] = []

    errors: list[str] = []

    def worker(i: int) -> None:
        client = Client(base)
        started = time.time()
        try:
            status, _ = client.request("POST", "/api/v1/ask",
                                       {"question": f"高血压表现 {i}", "deid_confirmed": True})
        except Exception as exc:  # noqa: BLE001
            with lock:
                errors.append(f"{type(exc).__name__}: {exc}")
            return
        elapsed = (time.time() - started) * 1000
        with lock:
            statuses.append(status)
            latencies.append(elapsed)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    started = time.time()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    total = time.time() - started

    ok = statuses.count(200)
    limited = statuses.count(429)
    record(f"并发 {n} 请求全部有响应", len(statuses) + len(errors) == n,
           f"200×{ok} 429×{limited} 异常×{len(errors)}")
    if errors:
        record("并发下无连接级异常", False, errors[0][:80])
    record("并发触发限流保护", limited > 0, f"429={limited}")
    if latencies:
        p95 = statistics.quantiles(latencies, n=20)[-1] if len(latencies) > 1 else max(latencies)
        record("并发下完成时间可控", total < 180,
               f"总耗时{total:.1f}s 中位{statistics.median(latencies):.0f}ms p95={p95:.0f}ms")


def test_permissions(c: Client) -> None:
    status, body = c.login("admin", "Admin@1234", remember=True)
    if status != 200:
        record("管理员登录", False, f"status={status}")
        return
    status, body = c.request("GET", "/api/v1/users")
    record("管理员可列账号", status == 200 and len(body.get("items", [])) >= 1,
           f"count={len(body.get('items', []))}")
    status, body = c.request("GET", "/api/v1/audit?limit=5")
    record("管理员可查审计", status == 200, f"count={len(body.get('items', []))}")

    # 普通账号不能访问管理接口
    c2 = Client(c.base)
    if c2.login("doctor01", "Doctor@1234")[0] == 200:
        status, _ = c2.request("GET", "/api/v1/users")
        record("普通账号访问用户管理被拒", status == 403, f"status={status}")
    else:
        record("普通账号登录", False, "doctor01 登录失败（可能已改密）")


def cleanup(c: Client, extra_ids: list[str] | None = None) -> None:
    """删除本次测试创建的会话，避免污染对话列表。"""
    ids = list(dict.fromkeys(CREATED + (extra_ids or [])))
    removed = 0
    for sid in ids:
        status, _ = c.request("DELETE", f"/api/v1/sessions/{sid}/purge")
        if status in (200, 204, 404):
            removed += 1
    # 兜底：清掉残留的测试前缀会话与空会话
    status, body = c.request("GET", "/api/v1/sessions")
    if status == 200 and isinstance(body, dict):
        for item in body.get("items", []):
            title = (item.get("title") or "")
            if title.startswith("[test]") or title in ("新对话", "New chat") or item.get("turn_count") == 0:
                c.request("DELETE", f"/api/v1/sessions/{item['id']}/purge")
                removed += 1
    print(f"清理测试会话：{removed} 条")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8090")
    ap.add_argument("--long-turns", type=int, default=14)
    ap.add_argument("--skip-long", action="store_true")
    args = ap.parse_args()

    print("=" * 60)
    print("① 认证")
    c = Client(args.base)
    test_auth(c, "admin", "Admin@1234")
    c.login("admin", "Admin@1234", remember=True)

    print("=" * 60)
    print("② 会话 CRUD")
    sid = test_sessions(c)

    print("=" * 60)
    print("③ 问答与脱敏")
    if sid:
        test_ask(c, sid)

    print("=" * 60)
    print("④ 权限")
    test_permissions(Client(args.base))

    if not args.skip_long:
        print("=" * 60)
        print("⑤ 长对话")
        lc = Client(args.base)
        lc.login("admin", "Admin@1234", remember=True)
        test_long_conversation(lc, args.long_turns)

    print("=" * 60)
    print("⑥ 并发")
    test_concurrency(args.base, 10)

    cleanup(c)

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print("=" * 60)
    print(f"合计 {total} 项，通过 {passed}，失败 {total - passed}")
    for name, ok, detail in RESULTS:
        if not ok:
            print(f"  ✗ {name}  {detail}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
