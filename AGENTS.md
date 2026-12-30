# OVPN Atlas — agent entry point

Read this first. Then `README.md` for the full manual.

**Desktop programme (Stage A gate):** the multi-agent transform to a PySide6
desktop VPN client is governed by `docs/architecture/` (SYSTEM_ARCHITECTURE,
INTERFACE_CONTRACTS, DECISIONS, REPOSITORY_AUDIT, COMPONENT_MAP, DATA_FLOW),
`docs/agents/` (assignments + integration status), `docs/qa/TEST_STRATEGY.md`
and `docs/security/THREAT_MODEL.md`. Do not start large-scale implementation
until the Stage B contracts/ADR-003 engine decision are approved.

## What this is
A local Windows app that **collects, validates, de-duplicates, organizes and
exports** authorized/public `.ovpn` files into SQLite + a filed library.
It never connects to VPN servers, never harvests credentials, never
bypasses authentication, and never deletes historical files/records.

## Map (folder = responsibility)
- `app/` — code. One job per file: `config` paths/settings · `database`
  SQLite · `collector` incremental engine · `validator` syntax checks ·
  `deduplicator` SHA256/naming · `categorizer` country/provider paths ·
  `source_manager` sources.json + HTTP/robots/retries · `scheduler`
  in-app timer + Task Scheduler CLI · `reporter` reports/cleanup/exports
  metadata · `main` Streamlit dashboard (8 pages)
- `sources/` — `sources.json` (what to collect) + `adapters/` (one file per
  source type: vpngate, local_directory, direct_url, provider_download, github_repo)
- `database/configurations/` — library copies (Country/Provider/*.ovpn)
- `database/metadata/manifests/` — per-source incremental manifests
- `database/backups/` — SQLite backups (rotation in settings)
- `archive/` — untouched archive of every distinct file ever collected
- `logs/`, `reports/` — execution logs and daily reports (metadata only)
- `scripts/` — headless job wrappers used by Task Scheduler
- `tests/` — pytest suite, mock fixtures only (no live endpoints)

## Run / verify
```powershell
powershell -ExecutionPolicy Bypass -File .\INSTALL.ps1   # venv, deps, DB, tasks
powershell -ExecutionPolicy Bypass -File .\START.ps1      # dashboard
.venv\Scripts\python.exe -m pytest tests -q               # tests
.venv\Scripts\python.exe -m app.scheduler incremental     # headless collect
.venv\Scripts\python.exe -m app.scheduler daily           # cleanup + report
.venv\Scripts\python.exe -m app.scheduler weekly          # full reconciliation
```

## Invariants (do not break)
1. User files in external folders are copied, never moved/modified/deleted.
2. Archive files are immutable: new content = new file (hash-suffixed name).
3. Exact duplicates (SHA256) are stored once; attribution accumulates in
   `config_sightings`.
4. Missing/superseded are statuses, not deletions.
5. Reports/exports metadata never contain config contents or key material.
6. Overlapping collections are blocked by `database/collector.lock`;
   interrupted runs are recovered to status `interrupted` on next start.
7. Only HTTPS sources; robots.txt honored where configured; GitHub token
   (if any) comes from the `GITHUB_TOKEN` env var, never from sources.json.
