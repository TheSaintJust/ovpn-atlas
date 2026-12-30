# Repository Audit — OVPN Atlas (Stage A)

Chief Engineer audit of the existing system before any desktop rewrite.
Evidence gathered by inspecting every module and running the test suite.

## 1. Existing architecture (as built, v1.1.0)

Local-first Python system. One process roles:

| Layer | Components | Responsibility |
|---|---|---|
| Sources | `sources/sources.json`, `sources/adapters/*` (vpngate, local_directory, github_repo, direct_url/provider_download) | List entries + download bytes. No validation, filing, or deletion. |
| HTTP | `app/source_manager.HttpClient` | Conditional GET (ETag/Last-Modified), exponential-backoff retries, Retry-After, robots.txt |
| Collection | `app/collector.CollectionEngine` | Locking, manifests, validate→hash→archive→library→DB ingest, missing detection, DB backup |
| Validation | `app/validator.py` | Extension, syntax, required directives, inline-block balance, external-ref and exec-directive warnings |
| Dedup | `app/deduplicator.py` + SHA256 in `database.py` | Exact-content dedup; attribution in `config_sightings` |
| Database | `app/database.py` (SQLite) | sources, configurations (per SHA256), identity_state (current version per source/server), sightings, collection_runs, exports |
| Scheduling | `app/scheduler.py` + `scripts/run_*.ps1` | In-app due-checks; Windows Task Scheduler jobs (6h incremental, daily, weekly) |
| Reporting | `app/reporter.py` | Daily report, pruning, metadata CSV/JSON (secret-free by construction) |
| UI | `app/main.py` (Streamlit, 8 pages) + `launcher.py`/`OvpnAtlas.exe` | Dashboard over the service layer; exe launches Streamlit on a free port |
| Companion | OvpnAutoShifter (separate repo/app) | Connects using exported folders; **Atlas itself never connects** |

## 2. Functionality inventory (verified working)

- Scheduled + manual incremental collection from VPNGate and local folders (live-verified: 97 fetched → 97 new; second run 97 unchanged, 0 downloaded; weekly reconciliation 97 checked, 0 lost).
- SHA256 exact-duplicate detection with multi-source attribution.
- Version history: changed content supersedes (old kept), vanished entries flagged `missing` (files kept). Live DB: 100 configs = 97 active + 3 missing, 11 countries.
- Immutable archive (`archive/<source>/<name>.<hash8>.ovpn`) + library (`database/configurations/<Country>/<Provider>/`).
- Validation with invalid-config isolation (archived, never filed to library).
- Source health: per-source last-checked/error in DB; per-run stats/history in Download History.
- Exports: folder, ZIP, individual files, metadata CSV/JSON; every export recorded.
- Recovery: collector lock (stale 2h), interrupted-run recovery to `interrupted`, pre-collection DB backups (keep N).
- Task Scheduler persistence proven end-to-end (triggered run recorded success, exit 0).

## 3. Test baseline

- **39/39 pytest passing** locally (Python 3.13, this machine) and in GitHub Actions on Windows with Python **3.12 and 3.13**.
- Coverage areas: validator, deduplicator, categorizer, database (persistence/search/lifecycle), source config + HTTP retry/robots, all 5 adapters (mocked HTTP), collector end-to-end (dedupe/changed/missing/invalid/lock/interrupted), scheduler due-logic, reporter secrecy, dashboard export helpers, Streamlit AppTest.
- No VPN-engine, desktop-UI, DNS/IPv6, credential-store, or performance tests exist — those modules do not exist yet.

## 4. Technical debt (accepted, prioritized)

| ID | Debt | Impact | Planned stage |
|---|---|---|---|
| TD-01 | Adapters loaded via `sys.path` insertion as top-level `adapters.*` (`app/source_manager.py`) | Fragile namespace; collision-prone | C: move to `app/profile_manager/adapters` with compat shim, no behaviour change |
| TD-02 | `collector.py` mixes locking, backup, storage, ingest orchestration (~340 lines) | Hard to unit-test storage/policy separately | D: extract ArchiveStore/ProfileService around existing methods |
| TD-03 | Schema created via `CREATE TABLE IF NOT EXISTS`; no `PRAGMA user_version`, no migration framework | Any schema change risks silent drift | C: migrations module + backup-before-migrate (ADR-006) |
| TD-04 | Settings are untyped nested dicts accessed by dotted strings | Typos fail silently at runtime | C/D: typed settings views with validation, file format unchanged |
| TD-05 | SQLite connections per call site; no `busy_timeout` policy documented | Background workers + UI concurrency untested | C: connection policy in contract (per-thread conns, WAL, busy_timeout) |
| TD-06 | Logging is per-module default config; redaction is by convention, not a filter | Credential leakage risk when auth arrives | G: central logging + redaction filter, tested |
| TD-07 | Streamlit `main.py` (~500 lines) runs jobs synchronously in the page | UI freezes during collection (spinner only) | F: PySide6 workers; Streamlit retained read-only during transition |
| TD-08 | Tests are flat `tests/`; no unit/integration/security/ui/e2e split | Stage gates hard to evidence per layer | H: split by layer, keep all 39 |
| TD-09 | `requirements.txt` uses open `>=` ranges | Non-reproducible installs | I: pin tested versions at release |
| TD-10 | Task-status parsing matches English `schtasks` CSV headers | Locale fragility | F/G: tolerate missing fields; already best-effort |
| TD-11 | Collector lock is PID+time only (no hostname/boot id) | Stale-lock edge cases on shared machines | H: add boot-id/hostname fields |
| TD-12 | No profile lifecycle/trust/expiry/connection-history fields in DB | Eligibility & trust cannot be expressed yet | C/D: additive schema (ADR-004/006) |
| TD-13 | Release exe is unsigned; no checksum publishing beyond GitHub asset digest | SmartScreen friction | I: document; signing only with a real certificate |

## 5. Risk register (top risks; full register in INTEGRATION_STATUS)

| ID | Risk | Severity | Mitigation / gate |
|---|---|---|---|
| R-01 | OpenVPN engine licensing/redistribution unresolved (Community vs OpenVPN 3) | High | Stage C evaluation spike; **no engine bundling** until licence reviewed (ADR-003). Dev builds use a locally installed engine only. |
| R-02 | No OpenVPN engine installed on the development machine | High (blocker for Stage E exit) | Install decision in Stage C; connection claims remain unverified until then |
| R-03 | Desktop runs non-elevated but OpenVPN needs route/tap privileges | High | Privilege-boundary design in Stage C (interactive service / helper), least-privilege review by Security |
| R-04 | Free/public profiles are untrusted (privacy, legality, malicious configs) | High | Trust policy default-deny/auto-connect off, inspection before eligibility (ADR-004), explicit user connection decision |
| R-05 | Kill-switch firewall rules could lock the user out | High | Deferred, experimental, off by default; emergency-restore tested before enabling (ADR-008) |
| R-06 | DB migration data loss | Medium | Backup-before-migrate, additive-only changes, restore drill (ADR-006) |
| R-07 | PySide6 packaging size + LGPL compliance | Medium | Desktop deps isolated (`requirements-desktop.txt`); dynamic-linking compliance checked at packaging |
| R-08 | Background collection contending with an active VPN session | Medium | Architectural separation (collector cannot touch engine) + Profile-update-during-connection test (Stage E/H) |
| R-09 | Credential handling through engine management interface | High | Credential Manager only, redaction filter, never logged (ADR-005) |

## 6. Environment baseline (measured)

Windows 11 Pro (build 26300) · Python 3.13.17 local (CI also 3.12) · 15.4 GB RAM ·
`D:` 184 GB free · git 2.53 + gh 2.103 (account `TheSaintJust`) ·
Streamlit 1.69/requests 2.34.2/pytest 9.2.0 in `.venv` ·
**PySide6: not installed** · **OpenVPN (any flavour): not installed** ·
Task Scheduler jobs for Atlas v1: registered and proven.
