# Security Policy / 安全说明

## Reporting a vulnerability / 报告漏洞

Please do **not** open a public issue for security problems.
Email **lirange86@outlook.com** with:

- what you found and where (file, endpoint, request);
- steps to reproduce;
- possible impact.

请不要用公开 issue 报告安全问题。发邮件到 **lirange86@outlook.com**，写清问题位置、复现步骤与影响。
This is a small research project maintained on a best-effort basis; expect an initial reply within a few days.

## Supported versions / 支持的版本

| Version | Supported |
|---|---|
| v1.0.x | yes |

## Security model / 安全模型

| Area | What the system does |
|---|---|
| Passwords | PBKDF2-HMAC-SHA256 (120k iterations), per-user salt |
| Session tokens | `data/tokens.json` stores only `sha256(token)`; raw token lives in the cookie only |
| Sessions per user | at most 10 active tokens; oldest evicted |
| Rate limiting | 10 requests per minute per user (per IP for guests); global concurrency 2 on `/ask` |
| De-identification | regex-based gate, user must confirm before submission; masked text goes to the model and the database |
| Guest sessions | kept in memory only, never persisted |
| Share links | expire after 7 days, revocable, view counter |
| Secrets | API key read from `DEEPSEEK_API_KEY` or local configuration; never stored in the repository |

## Known limitations / 已知限制

- Single-host deployment; SQLite is not intended for multi-instance sharing.
- De-identification is rule-based and does not reliably catch Chinese personal names.
- The project has not undergone an external security audit.
- Answers are evidence summaries, not medical advice; see `docs/data-license.md` for data terms.
