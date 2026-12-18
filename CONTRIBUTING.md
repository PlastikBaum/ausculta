# Contributing

1. Fork the repository and create a branch from `main`.
2. Keep commits in English, using Conventional Commits prefixes
   (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).
3. Run the checks before opening a pull request:

   ```powershell
   powershell -File scripts\test_all.ps1
   python tests\eval_quality_v2.py --gate
   ```

4. Do not commit anything under `data/`. Runtime data, restricted corpora and personal notes are
   ignored by `.gitignore`; see `docs/data-licence.md` for data terms.
5. For security issues, follow `SECURITY.md` instead of opening a public issue.
