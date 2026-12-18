# Self-hosting guide / 自建部署指南

Ausculta is a single-host service: one Go gateway, one Python engine, one SQLite file.
Whoever needs it can clone the repository, supply their own model key and corpora, and run it on
a laptop, an intranet server or a small cloud instance.

本系统是单机服务：一个 Go 网关、一个 Python 引擎、一个 SQLite 文件。仓库不提供公网实例，
需要的人可以自行克隆、自备模型密钥与语料，在本机或内网服务器上运行。

---

## 1. Requirements / 环境要求

| Item | Version |
|---|---|
| Python | 3.11 or newer (3.13 tested) |
| Go | 1.21 or newer (1.27 tested) |
| Node.js | 20 or newer (24 tested) |
| Model key | DeepSeek API key (`DEEPSEEK_API_KEY`), optional; without it the engine falls back to extractive answers |

## 2. Build and run / 构建与启动

```bash
git clone https://github.com/PlastikBaum/ausculta.git
cd ausculta

pip install -r requirements.txt
python src/check_data.py            # data self-check

cd src/web/client && npm install && npm run build && cd ../../..
cd src/web/server && go build -o clinicalqa . && cd ../../..
```

### Corpora / 语料

Restricted corpora are **not** distributed with the repository. Prepare them according to
`docs/data-license.md`; the scripts below regenerate everything under `data/processed/`:

```bash
python src/build_kg.py                    # knowledge graph (data/processed/kg.graphml)
python src/build_guideline_index.py       # guideline excerpts (NHS PDFs + CC-BY texts)
python src/build_guidelines_zh.py         # Chinese guidelines (local PDFs/HTML)
python src/build_recommendations.py       # NICE structured recommendations
```

### Start / 启动

```bash
export DEEPSEEK_API_KEY="sk-..."
./src/web/server/clinicalqa -addr :8090 -root .
```

Windows:

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
.\src\web\server\clinicalqa.exe -addr :8090 -root .
.\scripts\launch.ps1     # 自检 → 启动 → 打开浏览器
```

Flags: `-addr` listen address, `-root` project root, `-python` interpreter path (`-python` defaults to
the Anaconda path on Windows), `-dev` enables CORS and debug mode.

### Environment variables / 环境变量

| Variable | Default | Meaning |
|---|---|---|
| `DEEPSEEK_API_KEY` | — | Model key; without it answers fall back to extractive mode |
| `RAG_TEMPERATURE` | 0.3 | Sampling temperature (evaluation uses 0) |
| `RAG_FAST` | off | Skip the citation re-write pass to cut latency |
| `RAG_LLM_RERANK` | on | Set `0` to fall back to heuristic re-ranking |
| `RAG_CACHE` | on | Set `0` to disable the answer cache |

## 3. Accounts and administration / 账号与管理

**First start** creates the administrator and prints the initial password **once** in the log:

```
初始管理员账号：admin  初始密码：Admin@1234
```

Change it immediately (web settings or CLI below). Self-registration (`POST /api/v1/auth/register`)
is open and creates `clinician` accounts only; administrators cannot be self-registered.

### Admin API / 管理接口（需管理员会话）

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/users` | list accounts |
| POST | `/api/v1/users` | create account `{employee_no, name, role, password}` |
| POST | `/api/v1/users/:id/disable` | disable / enable `{disabled: true|false}` |
| POST | `/api/v1/users/:id/reset-password` | reset to a random password (returned once) |
| GET | `/api/v1/audit?limit=200` | audit trail |
| GET | `/api/v1/stats` | usage statistics |
| POST | `/api/v1/auth/logout-all` | revoke all sessions of current user |

### Admin CLI / 管理命令行

No third-party dependencies; works on Windows, Linux and macOS:

```bash
python scripts/admin_cli.py --base http://localhost:8090 login admin Admin@1234
python scripts/admin_cli.py users
python scripts/admin_cli.py create-user --id zhangws --name "Dr Zhang" --password Clinic2026
python scripts/admin_cli.py reset-password <user-id>
python scripts/admin_cli.py disable <user-id>
python scripts/admin_cli.py audit --limit 20
python scripts/admin_cli.py stats
python scripts/admin_cli.py change-password --old Admin@1234 --new Clinic2026
```

The session cookie is stored in `~/.ausculta_cli.json` (never the password).

## 4. Running as a service / 作为服务运行

**Linux (systemd)** — copy `deploy/ausculta.service` to `/etc/systemd/system/`, adjust paths and user:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ausculta
```

**Windows** — register the self-check as a scheduled task (every five minutes):

```powershell
schtasks /Create /TN AuscultaDoctor /SC MINUTE /MO 5 ^
  /TR "powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\ausculta\scripts\doctor.ps1 -Quiet"
```

**Reverse proxy** — see `deploy/nginx.conf` for an HTTPS-terminating sample. The gateway itself speaks
plain HTTP; terminate TLS in front of it.

## 5. Operations / 运维

| Topic | How |
|---|---|
| Backup | copy `data/app.db` (SQLite, WAL mode) while idle |
| Health check | `GET /api/v1/health` |
| Self-check | `scripts/doctor.ps1` (service, engine, corpora, database) |
| Tests | `scripts/test_all.ps1`, `python tests/eval_quality_v2.py --gate` |
| Logs | server stderr; `data/logs/doctor.log` for self-check history |

## 6. Security notes / 安全说明

- Single-host deployment; SQLite is not designed for multi-instance sharing.
- Tokens are stored hashed (`data/tokens.json`); passwords use PBKDF2-HMAC-SHA256.
- Guest sessions stay in memory and are never persisted.
- Audit log lives in `data/audit.jsonl`.
- Do not commit `data/` — the repository's `.gitignore` already excludes runtime data and restricted corpora.
