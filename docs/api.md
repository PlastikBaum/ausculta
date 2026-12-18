# 实验二 · 系统 API 文档（v1）

心血管临床决策辅助问答系统。定稿日期 2026-11-21。

> 配套文档：`session-storage.md`（存储与续接设计）、`decisions.md`（设计与参考来源）。

---

## 0. 通用约定

| 项 | 约定 |
|---|---|
| Base | `/api/v1`，版本写入路径；破坏性变更升 v2，旧版保留 6 个月 |
| 编码 | `application/json; charset=utf-8`；流式 `text/event-stream`；导出 `application/pdf` |
| 认证 | 登录下发 `HttpOnly` + `SameSite=Lax` + `Secure` cookie `sid`；脚本用 `Authorization: Bearer <token>` |
| 时间 | ISO 8601 带时区，如 `2026-11-21T10:30:00+08:00` |
| ID | `sess_` 会话、`msg_` 消息、`turn_` 轮次、`ev_` 证据、`job_` 任务，均为 ULID |
| 分页 | 游标式 `?cursor=<seq>&limit=20`，返回 `next_cursor`；不用 offset |
| 幂等 | `POST /ask`、`POST /export` 接受 `Idempotency-Key`，30 分钟内重复返回同一结果 |
| 追踪 | 每个响应带 `X-Request-Id`；错误体里同值 |
| 审计 | 所有写操作与问答自动写审计，客户端不传参 |
| 脱敏 | 提问与导出**必须先经脱敏确认**，见第 5 节 |

### 错误体

```json
{
  "error": {
    "code": "DEID_REQUIRED",
    "message": "检测到未脱敏的敏感信息，请确认后再提交",
    "detail": {"spans": [{"type": "name", "text": "张**"}]},
    "request_id": "req_01H..."
  }
}
```

---

## 1. 认证

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| POST | `/auth/login` | `{employee_no, password}` | 匿名 |
| POST | `/auth/logout` | 失效当前会话 | 登录 |
| GET | `/auth/me` | 当前用户、角色、科室 | 登录 |
| POST | `/auth/password` | `{old_password, new_password}` | 登录 |

**不自助注册**。账号由管理员开通（见第 2 节），首次登录 `must_change_password: true`。

```json
// POST /auth/login 响应
{
  "user": {"id": "u_01H", "employee_no": "10001", "name": "示例医生",
           "role": "clinician", "dept": "心内科"},
  "must_change_password": true,
  "expires_at": "2026-11-21T18:30:00+08:00"
}
```

会话有效期 8 小时，滑动续期；空闲 30 分钟不活动则过期。

---

## 2. 账号管理

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| GET | `/users?role=&dept=` | 账号列表 | 管理员 |
| POST | `/users` | `{employee_no, name, role, dept}` → 初始密码仅返回一次 | 管理员 |
| PATCH | `/users/{id}` | 改角色/科室 | 管理员 |
| POST | `/users/{id}/disable` | 停用；其会话转只读 | 管理员 |
| POST | `/users/{id}/reset-password` | 重置密码，返回一次性新密码 | 管理员 |

角色枚举：`clinician`（医生）、`pharmacist`（药师）、`researcher`（科研）、`dept_admin`（科室管理员）、`sys_admin`（系统管理员）。

科室管理员只能操作本科室账号；系统管理员可全部。

---

## 3. 会话

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| GET | `/sessions` | 我的会话列表 | 登录 |
| POST | `/sessions` | `{title?}` → 新建 | 登录 |
| GET | `/sessions/{id}` | 元信息：轮次、创建/更新时间、kb_version | 属主 / 共享只读 |
| PATCH | `/sessions/{id}` | 重命名 `{title}` | 属主 |
| DELETE | `/sessions/{id}` | 删除会话与证据快照（审计保留） | 属主 / 管理员 |
| GET | `/sessions/{id}/events?since=` | 事件流增量（见第 6 节续接语义） | 属主 / 共享只读 |
| POST | `/sessions/{id}/share` | `{expires_in_hours}` → `{url, token, expires_at}` | 属主 |
| DELETE | `/sessions/{id}/share` | 撤销分享 | 属主 |
| GET | `/shared/{token}` | 只读会话（不含患者标识，不含原文） | 持 token |
| POST | `/sessions/claim` | 认领匿名会话（见 3.2） | 登录 |

### 3.1 会话列表响应

```json
{
  "items": [
    {"id": "sess_01H", "title": "65 岁男性胸痛评估", "turn_count": 4,
     "created_at": "2026-11-21T09:00:00+08:00",
     "last_active": "2026-11-21T09:42:00+08:00", "state": "active"}
  ],
  "next_cursor": 128
}
```

### 3.2 认领匿名会话

匿名用户在浏览器本地产生的会话，登录后迁移到账号下。

```json
// POST /sessions/claim
{
  "sessions": [
    {"client_id": "c_01H", "title": "临时问答", "created_at": "...",
     "events": [{"seq":1,"type":"user","payload":{...},"ts":"..."}]}
  ]
}
// 响应
{"claimed": [{"client_id": "c_01H", "session_id": "sess_01J"}], "rejected": []}
```

限制：单次最多 20 个会话、总事件 ≤ 500 条；超出返回 `413 PAYLOAD_TOO_LARGE`。认领后前端删除本地记录。

---

## 4. 问答

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/sessions/{id}/ask` | 同步返回完整结果 |
| POST | `/sessions/{id}/ask/stream` | SSE 流式 |
| POST | `/sessions/{id}/turns/{turn_id}/cancel` | 取消生成 |
| POST | `/sessions/{id}/turns/{turn_id}/regenerate` | 重新生成（复用该轮证据） |
| POST | `/sessions/{id}/turns/{turn_id}/feedback` | `{helpful, reason?}` |

### 4.1 请求

```json
{
  "question": "65 岁男性，高血压合并糖尿病，近期胸痛，如何评估？",
  "deid": {
    "confirmed": true,
    "masked_question": "65 岁男性，高血压合并糖尿病，近期胸痛，如何评估？",
    "spans": []
  },
  "options": {"top_k": 3, "graph_depth": 1, "include_risk": "auto"}
}
```

- `deid.confirmed` 为 `false` 或缺失 → `422 DEID_REQUIRED`，`detail.spans` 列出自动检测到的候选。
- `question` 超过 500 字 → `400 VALIDATION`。
- `include_risk`：`auto`（默认，槽位足够才调实验一模型）/ `force` / `never`。

### 4.2 同步响应

```json
{
  "turn_id": "turn_01H",
  "answer": "……[1]……[2]……",
  "citations": [
    {"index": 1, "type": "paper", "paper_id": "PMC123", "title": "…", "bm25": 12.4},
    {"index": 2, "type": "kg", "path": "高血压 -并发症-> 冠心病"}
  ],
  "entities": [{"text": "高血压", "node": "高血压", "matched_by": "exact"}],
  "graph_paths": [{"from": "高血压", "relation": "并发症", "to": "冠心病"}],
  "papers": [{"id": "PMC123", "title": "…", "score": 12.4}],
  "snomed": [{"term": "hypertension", "concept_id": "38341003",
              "preferred": "Hypertensive disorder"}],
  "icd11": [{"code": "BA00", "name": "Essential hypertension"}],
  "risk": {"prob": 0.685, "band": "高风险", "triggered": true,
           "source": "exp1/rf", "missing_slots": []},
  "evidence_id": "ev_01H",
  "meta": {"model_version": "deepseek-chat@2026-09", "kb_version": "kg-20261121",
           "latency_ms": 4200, "degraded": false, "degrade_reason": null,
           "deid_applied": true}
}
```

`risk.triggered=false` 时 `prob/band` 为 `null`，`missing_slots` 说明缺哪些槽位。

### 4.3 流式事件序列

```
event: accepted   {"turn_id":"turn_01H","session_id":"sess_01H","queued_position":0}
event: retrieval  {"entities":[…],"papers":[…],"snomed":[…],"icd11":[…],"evidence_id":"ev_01H"}
event: risk       {"prob":0.685,"band":"高风险","triggered":true}
event: delta      {"text":"根据"}
event: delta      {"text":"现有证据"}
: keepalive                        ← 每 15 秒一次，防代理断连
event: done       {"citations":[…],"latency_ms":4200,"degraded":false}
```

失败与取消：

```
event: failed     {"code":"UPSTREAM_LLM","message":"生成超时，已保留检索证据"}
event: cancelled  {"by":"user","partial_chars":128}
```

每个事件带 `id: <seq>`（SSE 标准），供断线续接。

---

## 5. 脱敏

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/deidentify/scan` | `{text}` → 候选敏感片段 |
| POST | `/deidentify/confirm` | `{text, spans, action:"mask"\|"cancel"}` → 脱敏文本 + 确认凭据 |

```json
// POST /deidentify/scan 请求与响应
{"text": "张建国，住院号 20231145，男 65 岁"}
{"spans": [
  {"start": 0, "end": 3, "type": "name", "text": "张建国", "suggestion": "张**"},
  {"start": 8, "end": 16, "type": "admission_no", "text": "20231145", "suggestion": "****1145"}
], "model": "rules-v1"}
```

```json
// POST /deidentify/confirm 响应
{
  "masked_text": "张**，住院号 ****1145，男 65 岁",
  "token": "deid_01H...",           // 10 分钟内有效，绑定本次文本哈希
  "expires_at": "..."
}
```

规则：

1. 检测类型：姓名、住院号、门诊号、手机号、身份证、床号。
2. **不允许"跳过并保留原文"**：只能脱敏继续或取消。
3. 用户可增删/调整掩码范围（前端把 `spans` 改完再 confirm）。
4. `confirm` 落审计：类型与数量、操作者、时间、原文 `sha256`（**不存原文**）。
5. 界面必须显示「识别到 2 处姓名、1 处住院号」，不得只问"是否已脱敏"。
6. 免责文案固定：「系统已标出识别到的敏感信息，未识别的部分由提交者负责。」

`ask` 与 `export` 都要求携带 `deid.token` 或已确认的 `masked_question`，服务端二次校验文本哈希，不匹配返回 `409 DEID_TOKEN_MISMATCH`。

---

## 6. 事件续接

```
GET /sessions/{id}/events?since=137
Last-Event-ID: 137
```

三种响应：

| 情况 | `gap` | 客户端行为 |
|---|---|---|
| 137 之后的事件仍在窗口内 | `false` | 追加渲染 |
| 137 早于 `min_available_seq` | `true` | 整体重载：`checkpoint` + 最近窗口，提示"历史已压缩" |
| 会话不存在或已删 | — | `404 NOT_FOUND` |

```json
{"events": [...], "gap": false, "min_available_seq": 120,
 "checkpoint": null, "last_seq": 156}
```

**正在生成的一轮**：服务端 `turn_registry` 保存 `turn_id → {status, buffer, last_seq, ttl}`（TTL 5 分钟）。重连时：

- `status=running` → 客户端接管续推（`POST /turns/{id}/attach` 返回剩余 buffer）
- `status=done` 但客户端未收到 `done` → 补发
- 任务已消失 → 客户端标 `interrupted`，显示「生成中断，点击重新生成」

---

## 7. 证据

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/evidence/{evidence_id}` | 完整检索快照（实体、路径、文献片段、编码、kb_version） |

证据不可变：写入后带 `kb_version`，永不更新。

---

## 8. 知识底座查询

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/stats` | 图谱节点/边数、摘要数、术语数、版本 |
| GET | `/kg/search?q=&limit=5` | 节点检索 |
| GET | `/kg/node/{name}` | 节点详情（出入边、度中心性） |
| GET | `/papers/search?q=&k=3` | BM25 检索（调试用） |
| GET | `/snomed/lookup?term=` | 术语映射 |
| GET | `/icd11/search?q=` | 编码查询（服务端缓存 24h） |

---

## 9. 导出

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| POST | `/sessions/{id}/export` | 生成 PDF，同步返回二进制流 | 属主 / 管理员 |
| GET | `/exports/{export_id}` | 重新下载（7 天内有效） | 属主 |

请求：

```json
{"format": "pdf", "deid": {"token": "deid_01H..."},
 "options": {"include_evidence": true, "include_risk": true}}
```

响应头：`Content-Type: application/pdf`，`Content-Disposition: attachment; filename="会话_x.pdf"`。

规则：

- **默认 PDF**，也支持 `json`（仅属主）。
- 导出前强制脱敏确认（第 5 节）。
- 导出动作写审计：`action=export`、格式、页数、`export_id`。
- 导出的 PDF 里保留证据与模型/知识库版本，便于复核。

---

## 10. 审计

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| GET | `/audit?actor=&action=&from=&to=` | 分页查询，只读 | 管理员 |
| GET | `/audit/export` | 导出 CSV（异步，返回 `job_id`） | 系统管理员 |
| GET | `/jobs/{job_id}` | 异步任务状态与下载地址 | 发起人 |

`action` 枚举：`login` `logout` `ask` `export` `delete_session` `share_create` `share_revoke` `deid_confirm` `user_create` `user_disable` `kb_update` `model_switch`。

审计记录只追加，**任何角色都无删除权限**；按 180 天归档。

---

## 11. 系统

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 存活探针，不需鉴权 |
| GET | `/version` | 服务版本、模型版本、知识库版本 |
| GET | `/usage` | 当前账号配额（已用/上限/重置时间） |

---

## 12. 限流与配额

| 范围 | 限制 | 超限响应 |
|---|---|---|
| 问答 | 10 次/分钟/账号 | `429 RATE_LIMITED` + `Retry-After` |
| 查询类 | 60 次/分钟/账号 | 同上 |
| 单账号并发 | 2 | `409 SESSION_BUSY` |
| 全局并发 | 16（可配置） | 排队 30s，超时 `503 QUEUE_FULL` |
| 等待队列 | 30 | 同上 |
| 单次生成 | 2048 token / 60s | 截断并置 `degraded` |
| 每日配额 | 200 次/账号 | `429 QUOTA_EXCEEDED` |
| 首 token 超时 | 8s | `event: failed` |
| SSE 心跳 | 15s | — |

---

## 13. 权限矩阵

| 端点组 | clinician | pharmacist | researcher | dept_admin | sys_admin |
|---|---|---|---|---|---|
| `ask` / 自己的会话 | ✅ | ✅ | ✅ | ✅ | — |
| 本科室会话只读 | — | — | — | ✅ | ✅ |
| `users`（本科室） | — | — | — | ✅ | ✅ |
| `audit`（本科室） | — | — | — | ✅ | ✅ |
| `kb` / `model` 变更 | — | — | — | — | ✅ |
| `export` | ✅ 自己 | ✅ 自己 | ✅ 自己 | ✅ | ✅ |

---

## 14. 错误码

| code | HTTP | 含义 |
|---|---|---|
| `AUTH_REQUIRED` | 401 | 未登录/会话过期 |
| `FORBIDDEN` | 403 | 角色不足或非属主 |
| `NOT_FOUND` | 404 | 会话/证据/导出不存在 |
| `VALIDATION` | 400 | 字段缺失、超长（问题 ≤ 500 字） |
| `SESSION_BUSY` | 409 | 同会话已有请求在处理 |
| `DEID_REQUIRED` | 422 | 需先完成脱敏确认 |
| `DEID_TOKEN_MISMATCH` | 409 | 脱敏凭据与文本不符/过期 |
| `RATE_LIMITED` | 429 | 频率超限 |
| `QUOTA_EXCEEDED` | 429 | 每日配额用尽 |
| `QUEUE_FULL` | 503 | 全局队列满 |
| `PAYLOAD_TOO_LARGE` | 413 | 认领/导出超出上限 |
| `UPSTREAM_LLM` | 502 | LLM 超时或失败，已降级返回证据 |
| `RETRIEVAL_EMPTY` | 200 | 检索为空（**非错误**），`degraded=true` |

`RETRIEVAL_EMPTY` 用 200 是刻意设计：「知识库无证据」是正常业务结果，不应让前端走错误分支。

---

## 15. 三条实现约束

1. **降级必须可见**：`meta.degraded` 与 `degrade_reason` 由服务端写入事件，前端只负责显示，不得自行判断。
2. **每次 ask 必写审计**：与业务写入同一事务，避免"有回答无记录"。
3. **原文不落库**：脱敏后文本入库，原文只在内存中存活到本轮结束；审计存哈希。

---

## 16. 已定决策速查

| 项 | 结论 |
|---|---|
| 并发写 | 会话级短锁 + `409 SESSION_BUSY`，锁不覆盖 LLM 生成 |
| 续传窗口 | 最近 500 条或 1 小时（先到者） |
| 数据保留 | 事件日志 180 天；审计 180 天归档 |
| 审计一致性 | 与业务同库同事务 |
| schema 迁移 | 按版本分流解析器，旧版本只读 |
| 导出 | 默认 PDF，强制脱敏确认，导出进审计 |
| 证据快照 | 明文落盘（课程环境取舍），生产需整库加密 |
| 脱敏 | 自动检测 + 用户确认，禁止跳过保留原文 |

---

## 17. 匿名与账号（实现补充）

### 17.1 鉴权形态

业务接口统一使用**可选鉴权**：带 `sid` cookie 就识别身份，不带则以访客继续。

| 接口 | 匿名 | 登录 |
|---|---|---|
| `POST /ask`、`POST /ask/stream` | ✅ 无状态，不落盘 | ✅ |
| `GET/POST /sessions`、`/sessions/:id/*` | ✅ 仅访客会话（`owner_id = ""`） | ✅ 仅本人会话 |
| `/users*`、`/audit` | ❌ | 管理员 |

访客会话不出现在服务端列表里，存储交给浏览器 IndexedDB；登录时通过
`POST /sessions/claim` 迁入账号。

### 17.2 匿名问答

```
POST /api/v1/ask          一次性返回
POST /api/v1/ask/stream   SSE：retrieval / delta / done
```

请求体：`{question, history?, summary?, deid_confirmed}`。与登录版共用脱敏闸门
（422 `DEID_REQUIRED` / 409 `DEID_TOKEN_MISMATCH`），但**不创建会话、不写事件、不落盘**。

### 17.3 会话批量操作

| 方法 | 路径 | 说明 |
|---|---|---|
| DELETE | `/sessions` | 清空当前用户全部会话，返回 `{deleted}` |
| GET | `/sessions/export` | 导出当前用户会话（JSON 附件） |
| POST | `/sessions/claim` | 认领浏览器本地会话，单次 ≤ 20 个 |

### 17.4 账号管理补充

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/users/:id/disable` | `{disabled: bool}`，停用即吊销该用户全部令牌 |
| POST | `/users/:id/reset-password` | 返回一次性明文 `{password}`，并置 `must_change` |
| POST | `/auth/logout-all` | 吊销当前用户全部令牌 |
| GET | `/audit?actor=&action=&limit=` | 审计记录，仅管理员 |

### 17.5 审计动作

`login` `logout` `logout_all` `session_clear` `session_export`
`user_disable` `user_reset_password`。

存储为 `data/audit.jsonl`，只追加；不提供删除接口。
