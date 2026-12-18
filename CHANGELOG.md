# Changelog

## v1.0.0 — 2026-12

First public release.

### Added
- Evidence-grounded Q&A: three-way retrieval (NICE structured recommendations, Chinese guidelines,
  English guidance and PubMed abstracts) with LLM re-ranking.
- Five post-generation checks: citation re-write, claim audit, numeric grounding, structure
  completion, verbatim guideline preface.
- Knowledge graph (2,337 nodes / 3,204 edges) with ICD-10 / ICD-11 / SNOMED mappings.
- Sessions in SQLite behind a `SessionStore` interface; pinning, archiving, trash, summaries.
- Accounts: PBKDF2 passwords, hashed tokens, device list, rate limiting, de-identification gate.
- Self-registration, share links, admin overview, audit trail.
- 60-question evaluation with a pass/fail gate; self-healing script; answer cache.

### Known limitations
- Chinese guideline coverage is incomplete; no vector retrieval.
- Rule-based de-identification does not reliably catch Chinese personal names.
