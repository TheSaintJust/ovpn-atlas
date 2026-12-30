# Test Strategy (Agent 06 — QA & Reliability)

## Baseline (Stage A, measured)

- `pytest tests -q` → **39 passed** locally (Python 3.13) and in GitHub
  Actions on Windows for Python **3.12 + 3.13** (run 52657207577).
- Existing coverage: validator, deduplicator, categorizer, database
  (persistence/search/supersede/missing), source config, HTTP retry/robots,
  adapters (mocked), collector E2E (dedupe/changed/missing/invalid/lock/
  interrupted), scheduler due-logic, reporter secrecy, dashboard helpers,
  Streamlit AppTest.
- Stage C addition (**52 total**): schema migrations (v1→v2, backup,
  idempotent), profile lifecycle + eligibility, SecurityPolicy decisions,
  server query, core models/settings/registry.
- **Gate rule:** the 39 tests are never weakened or deleted to make a
  change pass; refactors keep them green byte-for-behaviour.

## Target layout (Stage H; additive, existing files move with imports intact)

```
tests/unit/        core models, policy, state machines, migrations, credentials (fake store)
tests/integration/ collector+DB+ProfileService, ConnectionService+mock engine, background jobs
tests/security/    malicious profiles, traversal, secret-redaction, exec-directive policy
tests/ui/          PySide6 page smoke (offscreen), navigation, disabled-control states
tests/e2e/         opt-in live engine test (skipped unless OVPN_E2E_ENGINE=1 and engine present)
```

## Required scenarios by stage

| Scenario | Stage | Type |
|---|---|---|
| Profile lifecycle transitions + expiry | C | unit |
| Migration from v1 schema (backup taken, data intact, re-run idempotent) | C | integration |
| Mock-engine lifecycle: connect→verifying→connected→traffic→disconnect; auth failure; timeout; crash mid-connection; reconnect policy bounds | D | integration (mock), e2e (live, opt-in) |
| Real connection verified (external IP changes; assigned IP recorded) | D | e2e, manual evidence attached to release notes |
| Profile updated while connected → session untouched, new version pending | F | integration |
| Collection while GUI closed (Task Scheduler headless) | F | integration (existing proof carried forward) |
| GUI never blocks: collect/connect during page interaction | E | ui |
| Malicious profile (exec directives, traversal ZIP, oversized) blocked/quarantined | G | security |
| Secrets absent from logs/DB/reports/settings (grep assertions) | G | security |
| DNS/IPv6/external-IP diagnostics connected vs disconnected | G | security/e2e — facts asserted, marketing claims forbidden |
| App restart during collection → interrupted recovery; restart with active connection record → reconciled to disconnected/failed, never fake-connected | F/G | integration |
| 10,000-record DB: search/filter/paginate latency sane on this hardware | G | performance (generated fixtures) |
| Windows 10 + 11 install/launch matrix | H | manual/CI smoke |

## Release gates (all must pass)

1. Full suite green locally **and** in CI (3.12 + 3.13).
2. No test skipped to hide a failure (explicit opt-in skips only for live-engine e2e, reported as such).
3. Security suite green; redaction grep clean.
4. Installer reproducibility: fresh `.venv` + `INSTALL.ps1` on a clean
   Windows VM/user profile produces a working app (documented evidence).
5. Release checklist in `docs/agents/INTEGRATION_STATUS.md` fully evidenced.
