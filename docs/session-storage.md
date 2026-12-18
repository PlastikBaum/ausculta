# 实验二 · 会话存储与续接设计

定稿 2026-11-21。配套：`api.md`（接口）、`decisions.md`（参考来源与取舍）。

---

## 1. 决策总表

| # | 决策 | 结论 | 理由 |
|---|---|---|---|
| 1 | 并发写同一会话 | 会话级短锁 + `409 SESSION_BUSY` | 锁只覆盖「分配 seq + 写事件」，不覆盖 LLM 生成 |
| 2 | 增量续传窗口 | 最近 **500 条** 或 **1 小时**，先到者 | 窗口管"能否无缝续上"，不删数据 |
| 3 | 事件日志保留期 | **180 天**，到期归档 | 与审计同期，便于对账 |
| 4 | 审计一致性 | 与业务**同库同事务** | 医疗场景下不允许"有回答无记录" |
| 5 | schema 迁移 | 按版本分流解析器，旧版只读 | 与 dsh 的 `session.v4.jsonl.zstd` 同一思路 |
| 6 | 导出 | 默认 **PDF**，强制脱敏确认 | 导出是数据外流，必须留痕 |
| 7 | 证据快照 | 明文落盘（课程环境） | 生产须整库加密，报告中注明取舍 |
| 8 | 脱敏 | 自动检测 + 用户确认，禁止跳过 | 自动检测必然有漏，责任须可追溯 |
| 9 | 匿名会话 | 浏览器 IndexedDB，服务端仅内存 30 分钟 | 匿名即"我不认识你"，不应落盘 |
| 10 | 降级可见性 | 服务端写进事件，前端只显示 | 判断逻辑单点，避免多端不一致 |

---

## 2. 三库分离

```
业务库（PostgreSQL）
  users / sessions / messages / events / evidence_index / exports
审计库（同库不同 schema，只允许 INSERT）
  audit
对象存储 / 文件
  evidence/<session_id>/<turn_id>.json     完整检索快照，不可变
```

**为什么审计与业务分表不分库**：物理上同库可以同事务；逻辑上独立表 + 无删除权限，保证管理员删会话也删不掉审计。若真实部署要求物理隔离，则改为双写 + 对账任务，代价是延迟与复杂度。

---

## 3. 表结构

```sql
CREATE TABLE sessions (
  id          text PRIMARY KEY,              -- sess_<ulid>
  owner_id    text NOT NULL REFERENCES users(id),
  title       text NOT NULL DEFAULT '新对话',
  next_seq    bigint NOT NULL DEFAULT 0,     -- 事件序号分配器
  turn_count  int NOT NULL DEFAULT 0,
  kb_version  text NOT NULL,
  state       text NOT NULL DEFAULT 'active',-- active | read_only | deleted
  created_at  timestamptz NOT NULL DEFAULT now(),
  last_active timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE events (
  session_id text NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  seq        bigint NOT NULL,
  event_id   text NOT NULL UNIQUE,
  type       text NOT NULL,   -- user|retrieval|risk|assistant|checkpoint|failed|cancelled
  payload    jsonb NOT NULL,
  ts         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, seq)
);
CREATE INDEX ON events (session_id, seq);

CREATE TABLE turns (
  id          text PRIMARY KEY,              -- turn_<ulid>
  session_id  text NOT NULL,
  status      text NOT NULL,                 -- running|done|failed|cancelled
  evidence_id text,
  model_version text,
  started_at  timestamptz NOT NULL DEFAULT now(),
  ended_at    timestamptz
);

CREATE TABLE evidence_index (
  id         text PRIMARY KEY,               -- ev_<ulid>
  session_id text NOT NULL,
  turn_id    text NOT NULL,
  kb_version text NOT NULL,
  path       text NOT NULL,                  -- 快照文件相对路径
  sha256     text NOT NULL
);

CREATE SCHEMA IF NOT EXISTS audit;

CREATE TABLE audit.audit (
  id        bigserial PRIMARY KEY,
  ts        timestamptz NOT NULL DEFAULT now(),
  actor_id  text,
  action    text NOT NULL,
  target    text,
  ip        inet,
  ua        text,
  result    text,
  detail    jsonb
);
-- 只授予 INSERT/SELECT，不授予 UPDATE/DELETE
```

---

## 4. 并发写：短锁

```
请求到达
  ├─ 幂等检查（Idempotency-Key → 已有 turn 则直接返回）
  ├─ 获取会话短锁（≤3s，拿不到 → 409 SESSION_BUSY + Retry-After: 2）
  │    ├─ seq = next_seq + 1; next_seq++
  │    ├─ INSERT event(user)
  │    └─ 释放锁            ← 锁在此结束，毫秒级
  ├─ 检索 + LLM 生成（无锁，可并发）
  └─ 流式输出时：每 500ms 或每 200 字批量追加
       └─ 再次取短锁 → 追加 delta 事件 → 释放
```

规则：

- **锁不覆盖生成**。整轮持锁会让第二个请求等一分钟，等于串行化。
- **delta 不逐条入库**。内存缓冲后批量追加，单轮写入次数从数百降到十几次。
- **多实例**：`SELECT ... FROM sessions WHERE id=? FOR UPDATE`，或 Redis `SET lock:{sid} NX PX 5000` 配合 fencing token（写入时校验 token 单调递增，防止旧锁持有者覆盖）。
- **锁超时兜底**：持有超过 120 秒强制释放并置该 turn 为 `failed`，避免死锁。

---

## 5. 续传语义

```
GET /sessions/{id}/events?since=137
```

服务端计算 `min_available_seq = max(seq) - 500`（或按时间窗），然后：

| 条件 | 返回 | 客户端 |
|---|---|---|
| `since >= min_available_seq` | `gap:false` + 增量 | 追加渲染 |
| `since < min_available_seq` | `gap:true` + `checkpoint` + 最近窗口 | 整体重载并提示"历史已压缩" |
| 会话不存在 | 404 | 报错/新建 |

**生成中的接管**：`turn_registry`（内存，TTL 5 分钟）

```
turn_id → { status, buffer: string, last_seq, started_at }
```

- 重连且 `status=running` → `POST /turns/{id}/attach` 返回缓冲尾部，客户端从该处续读
- 服务重启导致注册表丢失 → 客户端把该条标 `interrupted`，提供「重新生成」

---

## 6. 脱敏与审计字段

`deid_confirm` 审计记录的 `detail`：

```json
{
  "types": {"name": 2, "admission_no": 1},
  "spans_count": 3,
  "original_sha256": "9f2c…",
  "masked_chars": 14,
  "token_id": "deid_01H…",
  "text_length": 42
}
```

- **不存原文**，只存哈希与统计；需要核对时可对候选文本重算哈希比对。
- 导出审计额外记 `format`、`pages`、`export_id`。
- 若用户取消（`action=cancel`），同样落一条，用于观察"检测误报率"。

---

## 7. 匿名会话（浏览器）

```javascript
// IndexedDB: clinical_qa v1
sessions { id, title, created_at, last_active, turn_count }
events   { id, session_id, seq, type, payload, ts }
outbox   { id, payload }        // 未确认发送，离线重试
meta     { key, value }         // schema_version, last_cleanup
```

- 上限：20 会话 / 50 MB / 30 天，超限按 `last_active` 淘汰
- 服务端仅为匿名会话保留 30 分钟内存上下文（续答与指代消解），**不落盘**
- 登录后通过 `POST /sessions/claim` 迁移，成功后删除本地记录

---

## 8. 版本与迁移

- 事件 payload 带 `v` 字段（当前 `v: 1`）
- 读取器按 `v` 分流解析，未知版本拒绝并提示升级
- 会话目录/文件命名沿用 `session.v4.jsonl.zstd` 风格：版本进文件名，肉眼可辨
- 迁移策略：**只读兼容，不批量改写**；需要转换时导出再导入

---

## 9. 与生产环境的差距（报告中如实写）

| 项 | 本实验 | 生产要求 |
|---|---|---|
| 证据快照加密 | 明文 | 整库加密 + 密钥托管（KMS） |
| 审计存储 | 同库不同 schema | 物理隔离 + WORM 存储 |
| 多实例锁 | 单实例进程锁 | 分布式锁 + fencing token |
| 备份 | 无 | 定期备份 + 恢复演练 |
| 等保 | 未做 | 按院内要求做等级保护测评 |
| 数据出境 | 不涉及 | LLM 若为境外服务需评估 |

---

## 9. 落地形态（实现补充）

| 数据 | 位置 | 保留策略 |
|---|---|---|
| 登录用户会话 | `data/sessions/<id>/events.jsonl` | 180 天 |
| 访客会话 | 浏览器 IndexedDB（`clinical_qa` 库） | 由用户浏览器决定 |
| 账号 | `data/users.json`（PBKDF2-HMAC-SHA256，12 万次迭代） | 直到停用 |
| 登录令牌 | `data/tokens.json`（30 天 / 8 小时，滑动续期） | 过期即清 |
| 审计 | `data/audit.jsonl` | 只追加 |

### 9.1 访客不落盘

访客问答走 `POST /ask`，Go 侧不建会话目录、不写事件文件，问完即走。
`Store.Append` 对 `Ephemeral` 会话直接返回内存事件，跳过磁盘写入。

### 9.2 审计同事务

审计写入在业务动作之后、响应之前完成；写入失败不阻断业务，但会在日志中留下缺口，
这一点在报告中作为已知取舍说明。
