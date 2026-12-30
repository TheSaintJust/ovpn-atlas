# OVPN Atlas

[![Tests](https://github.com/TheSaintJust/ovpn-atlas/actions/workflows/tests.yml/badge.svg)](https://github.com/TheSaintJust/ovpn-atlas/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows-0078D6.svg)](https://www.microsoft.com/windows)

*A local Windows system for collecting, validating, de-duplicating and
organizing OpenVPN configurations — an atlas of `.ovpn` files, by country.*

A local Windows application that **collects, validates, de-duplicates,
organizes and exports** authorized/public OpenVPN `.ovpn` configuration
files from multiple sources into a searchable SQLite database and a filed
library under `D:\OVPN-Manager`.

**Product principles (enforced by design):**

- Never harvests private credentials; never bypasses authentication, paywalls, or access controls.
- Only HTTPS sources. Nothing behind a login is fetched — download account-only
  provider configs yourself in a browser and drop them in `import_local\` instead.
- Preserves original files: every distinct file ever collected is kept in
  `archive\` (changed configs become new versions; nothing is silently overwritten).
- Source attribution is kept for every file, including duplicate sightings.
- **Never connects** to any VPN endpoint. Collecting a config is not trusting
  it — validation is purely syntactic (see Validation below).
- No telemetry. The only network traffic is fetching the sources you configured.
- No fake data and no dead buttons: every dashboard control is wired to real code.

Companion app: **OvpnAutoShifter** (built separately) auto-connects using
`.ovpn` files. OVPN Manager *feeds* it: export a selection to a folder and
point the Shifter's "Local .ovpn folder" setting at that export folder.
The two apps are independent; Manager contains no connecting code at all.

---

## Installation

Prerequisites: Windows 10/11 and **Python 3.12+**
(from <https://www.python.org/downloads/> — tick *"Add python.exe to PATH"*).

```powershell
cd D:\OVPN-Manager
powershell -ExecutionPolicy Bypass -File .\INSTALL.ps1
```

`INSTALL.ps1` does all of the following:

1. Checks that Python 3.12+ is installed (stops with instructions if not).
2. Creates the directory structure (`app`, `sources\adapters`, `database\…`,
   `archive`, `logs`, `reports`, `scripts`, `tests`, `config`, `import_local`).
3. Creates a virtual environment in `.venv\` and installs `requirements.txt`
   (Streamlit, requests, pytest).
4. Initializes the SQLite database (`database\ovpn.db`) and default settings.
5. Registers the Windows Task Scheduler jobs (see *Scheduling*).
   Skip with `-SkipSchedulerTasks` and register later from the dashboard.

Launch the dashboard any time with:

```powershell
powershell -ExecutionPolicy Bypass -File .\START.ps1            # http://127.0.0.1:8501
powershell -ExecutionPolicy Bypass -File .\START.ps1 -Port 9000  # custom port
```

Then open the printed address in your browser. `START.ps1` runs Streamlit
headless-locally (127.0.0.1 only) so it starts instantly with no prompts.

**Desktop exe:** after installing once, you can also just double-click
**`OvpnManager.exe`** in the project root. It is a small launcher (built by
`build_manager_exe.bat` from `launcher.py`) that starts the same dashboard
on a free local port and opens your browser; closing it stops the dashboard.
It uses the `.venv` created by `INSTALL.ps1`, so run the installer once first.
`START.ps1` remains the always-works alternative.

Manual equivalent (advanced): create `.venv`, `pip install -r requirements.txt`,
run `.venv\Scripts\python.exe -m app.database init`, then
`.venv\Scripts\python.exe -m app.scheduler register-tasks`, then
`.venv\Scripts\python.exe -m streamlit run app\main.py --server.port 8501 --server.address 127.0.0.1 --server.headless true`.

## Configuration

### `config\settings.json`

| Setting | Default | Meaning |
|---|---|---|
| `schedule.incremental_interval_hours` | 6 | Hours between incremental collections |
| `schedule.incremental_start_time` | 08:00 | Anchor time for the Task Scheduler hourly job |
| `schedule.daily_time` | 03:00 | Daily cleanup/report time |
| `schedule.weekly_day` / `weekly_time` | SUN / 04:00 | Weekly reconciliation |
| `schedule.in_app_auto_update` | true | While the dashboard is open, run due jobs automatically |
| `retention.db_backups` | 10 | Database backups kept (before each collection) |
| `retention.logs_days` / `reports_days` | 30 / 90 | Daily cleanup prunes older logs/reports |
| `http.timeout_sec`, `http.max_retries`, `http.backoff_base_sec` | 30 / 3 / 1.0 | Request timeout and exponential-backoff retries |
| `safety.max_file_mb`, `max_zip_mb`, `max_zip_entries` | 2 / 50 / 5000 | Hard limits; oversized files/bundles are refused |
| `dashboard.page_size` | 50 | Library rows per page |
| `export.default_folder` | `exports` | Default export destination (relative to project root) |

Edit in the dashboard's **Settings** page or by hand. After changing
schedule times/intervals, re-register the tasks (Scheduler page button or
`register-tasks` CLI) for Task Scheduler to pick them up.

### Sources — `sources\sources.json`

Sources are JSON objects. Enable/disable any source individually, in the
dashboard (**Source Manager**) or by editing the file. Every source needs
`name`, `source_key` (unique slug; auto-derived from the name if omitted),
`type`, and `enabled`.

| Type | Required fields | Behavior |
|---|---|---|
| `vpngate` | — (`url` optional override) | Public VPNGate list (`vpngate.net/api/iphone`). Country/provider/ping/speed come from the list itself. No account needed. |
| `local_directory` | `path` | Recursively scans a folder you point it to (relative to project root OK). Files are **copied only** — never moved/modified. Optional `provider`, `country_code/name`, `recursive`. |
| `github_repo` | `repo` (`owner/name`) | Lists `.ovpn` files in a public GitHub repo via the API (`branch`, optional `path_prefix`). Unauthenticated API limit is 60 req/hour — set a `GITHUB_TOKEN` **environment variable** (never in this file) to raise it. |
| `direct_url` | `url` (https) | A single downloadable `.ovpn` file, or a `.zip` bundle (`"bundle": true`, or any URL ending `.zip`). Conditional requests (ETag/Last-Modified) skip re-downloads. ZIP members with traversal paths are refused. |
| `provider_download` | `url` (https) + `provider` | Official provider download links that a provider publishes **without login**. Same mechanics and limits as `direct_url`; robots.txt is respected. |

Notes on correctness and courtesy:

- **Conditional requests:** per-source and per-file ETags/Last-Modified are
  stored in `database\metadata\manifests\`. A `304` means *unchanged* —
  the file's last-seen timestamp is refreshed without re-downloading.
- **Retries:** network errors, HTTP 429 and 5xx are retried with exponential
  backoff (honoring `Retry-After`). One failing source/entry never stops the others.
- **robots.txt:** `direct_url`/`provider_download` check robots.txt and skip
  disallowed URLs (recorded as a source error). API-style sources (VPNGate list,
  GitHub API) are official programmatic interfaces.
- **Attribution:** the source name/key is stored on every config and every
  duplicate sighting, forever.

Example additions:

```json
{ "name": "My GitHub configs", "source_key": "my-github", "type": "github_repo",
  "repo": "someone/ovpn-configs", "branch": "main", "enabled": true },
{ "name": "Provider X bundle", "source_key": "provider-x", "type": "provider_download",
  "provider": "Provider X", "url": "https://provider.example.com/configs.zip", "enabled": true }
```

The shipped file also contains two **disabled examples** (edit or delete them).

## Scheduling

Three cooperating layers; overlapping runs are prevented everywhere by a
lock file (`database\collector.lock`), recovered automatically after a crash:

1. **In-app timer** — while the dashboard is open, it checks every minute
   and runs whatever is due (respecting `in_app_auto_update`).
2. **Windows Task Scheduler** (created by `INSTALL.ps1` or the Scheduler page):
   - `OVPN Manager Incremental` — every `incremental_interval_hours`, runs `scripts\run_incremental.ps1`
   - `OVPN Manager Daily Cleanup` — daily, runs `scripts\run_daily.ps1`
   - `OVPN Manager Weekly Reconciliation` — weekly, runs `scripts\run_weekly.ps1`
3. **Manual** — dashboard buttons, or the CLI below.

Pause/resume/remove the Task Scheduler jobs from the dashboard's
**Update Scheduler** page — or in Windows' own Task Scheduler app
(`taskschd.msc`). CLI equivalents:

```powershell
.venv\Scripts\python.exe -m app.scheduler register-tasks
.venv\Scripts\python.exe -m app.scheduler task-status
.venv\Scripts\python.exe -m app.scheduler unregister-tasks
schtasks /Run /TN "OVPN Manager Incremental"
```

Every execution (manual, in-app, or scheduled) is logged to
`logs\scheduler.log` and recorded as a row in the Download History.

## Updating (collecting)

```powershell
.venv\Scripts\python.exe -m app.scheduler incremental   # new/changed only (default)
.venv\Scripts\python.exe -m app.scheduler daily          # backup pruning, integrity, report
.venv\Scripts\python.exe -m app.scheduler weekly         # full reconciliation (ignores conditionals)
```

What a collection run does, per enabled source:

1. List entries (with conditional requests when possible).
2. Skip files whose manifest hash is unchanged.
3. Download only new/changed files; validate each (`valid` / `warning` / `invalid`).
4. SHA256 the bytes. **Exact duplicates** are stored once — the sighting
   (source + server + time) is recorded instead of a second copy.
5. A changed file for the same server becomes a **new version**; the previous
   version is kept in `archive\` with status `superseded`.
6. Servers absent from a complete listing are flagged `missing` — records and
   files are kept, never deleted. A failed update never touches the last known good copy.
7. Library copies (valid/warning only) are filed under
   `database\configurations\<Country>\<Provider>\<file>.ovpn`;
   **every** distinct content (including invalid) is archived under
   `archive\<source>\<file>.<hash8>.ovpn`.

Country is recorded **only when a source reliably provides it**
(VPNGate, or your own labels on a source). Manager never guesses a country
from a hostname/IP — unknown entries show as Unknown.

### Validation

Checks: `.ovpn` extension, size limits, UTF-8 decodability, balanced inline
blocks (`<cert>`, `<key>`, …), required client structure (`client`, `dev`,
`remote host port` with sane port), referenced external files present alongside
(missing references are a *warning* — bundles often ship certs separately),
and caution flags for configs that execute local commands (`up`, `plugin`, …).
**Syntactic validity does not mean the endpoint works**, and Manager never tests
by connecting.

## The dashboard

Eight pages (sidebar):

1. **Overview** — totals, active/new/invalid/duplicate counts, enabled sources,
   last successful update, country/provider charts, recent runs, **Collect now**.
2. **Configuration Library** — search (filename/hash) + filters (country,
   provider, source, validation, archive status) + sort (newest/oldest/provider),
   paging, per-config details and validation messages, single-file download,
   and exports (below).
3. **Source Manager** — every source with enable/disable, a real *Check*
   (lists entries without downloading), confirmed removal (files/records kept),
   and an add-source form.
4. **Update Scheduler** — schedule settings, Task Scheduler status
   (last/next run, result), register/pause/resume/remove jobs, run-any-job-now.
5. **Validation Results** — browse configs by validation status with messages.
6. **Duplicate Report** — configs seen from multiple sources, with full attribution.
7. **Download History** — every collection run and export, with per-run stats.
8. **Settings** — schedule/retention/HTTP/safety settings, storage paths,
   *Backup database now*, *Integrity check*.

## Exporting

From the Library page, select configurations on the current page, then:

- **Export selected to folder** — copies the `.ovpn` files to your chosen
  folder (name collisions get a hash suffix; nothing is overwritten).
  *To feed OvpnAutoShifter:* export to a folder, then set the Shifter's
  *Local .ovpn folder* to that same folder.
- **Prepare ZIP download** — one ZIP of the selected files via the browser.
- **Individual download** — in the details pane.
- **Export metadata as CSV / JSON** — the page's rows as metadata only.
  Metadata exports never contain configuration contents or key material.

Every folder/ZIP export is recorded in Download History.

## Database backup and recovery

- Before every collection, the collector writes a timestamped SQLite backup
  to `database\backups\ovpn-YYYYMMDD-HHMMSS.db` (keeps the newest
  `retention.db_backups`). You can also back up anytime from **Settings**.
- **To restore:** stop the dashboard (Ctrl+C), pause/remove the scheduled jobs,
  then copy the chosen backup file over `database\ovpn.db` (also delete any
  `ovpn.db-wal`/`-shm` side files), and verify with:

  ```powershell
  .venv\Scripts\python.exe -m app.database init   # prints integrity result
  ```

- Files in `archive\` and `database\configurations\` are plain `.ovpn` copies;
  they remain valid even if you lose the database (re-import `archive\` via a
  `local_directory` source pointing at it).

### Database schema (summary)

`sources` (config + last-check state) · `configurations` (one row per distinct
SHA256: filename, country, provider, source, validation status + messages,
archive status `archived|superseded|missing`, paths, first/last seen) ·
`identity_state` (current version per source/server identity) ·
`config_sightings` (every source attribution) · `collection_runs` ·
`exports`. Indexed by hash, country, provider, source, statuses, identity, dates.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `INSTALL.ps1`: "Python was not found" / wrong version | Install Python 3.12+ from python.org with *Add to PATH*, re-run install. |
| `START.ps1`: "Streamlit is not installed" | Run `INSTALL.ps1` (creates `.venv` + installs requirements). |
| Dashboard port already in use | `START.ps1 -Port 9000` (or close the other app using 8501). |
| First collection finds 0 configs | Check the source's *Check* result and `logs\scheduler.log`; VPNGate needs internet access to `vpngate.net`. Local sources need files in the configured folder. |
| GitHub source: rate-limit error | Unauthenticated GitHub API allows 60 req/hour. Set a `GITHUB_TOKEN` env var (fine-grained, read-only is enough) or wait. |
| A scheduled job's result is non-zero | Open `logs\scheduler.log`; check the run's error in Download History. Exit `2` = partial (some sources failed, good data kept); `1` = job failed. |
| "Another collection is running" | A collection (manual/scheduled/in-app) holds the lock. Wait for it, or — if a crashed run left a stale lock (>2h) — it is recovered automatically on the next start. |
| Config shows only a *warning* about an external file | The `.ovpn` references a separate cert/key file that wasn't alongside it. That's common for bundles; the config is filed as warning-valid and the note is shown in Validation Results. |
| Database integrity worries | Settings → *Run database integrity check*, or `python -m app.database init` prints the result. Restore from `database\backups\` if needed (above). |

## Tests

```powershell
.venv\Scripts\python.exe -m pytest tests -q
```

The suite uses mock fixtures only (no live endpoints): validator rules,
hashing/de-duplication, categorizer path safety, SQLite operations and
persistence, all five source adapters (including conditional requests,
ZIP safety, GitHub tree parsing), HTTP retry/backoff and robots parsing,
end-to-end collection (dedupe, changed, missing, invalid, lock overlap,
interrupted-run recovery), scheduler due-logic, reporter secrecy
(no key material in reports/exports), dashboard export helpers, and a
headless AppTest run of the real dashboard script.

## Project structure

```
OVPN-Manager/
  app/            code (one responsibility per file; see AGENTS.md)
  sources/        sources.json + adapters/
  database/       ovpn.db, configurations/ (library), metadata/ (manifests), backups/
  archive/        immutable archive of every distinct collected file
  logs/  reports/ scripts/   tests/
  config/         settings.json
  import_local/   drop your own .ovpn files here for the local source
  OvpnAtlas.exe   double-click launcher (uses .venv; see launcher.py)
  assets/         brand icon (icon.png / app.ico, generated by scripts/make_icon.py)
  INSTALL.ps1  START.ps1  build_manager_exe.bat  requirements.txt  README.md  AGENTS.md
```

## Updating the app itself

`git pull` (or recopy the project) → re-run `INSTALL.ps1` (it reuses the
existing `.venv`, database and settings; Task Scheduler jobs are refreshed
with `/F`). Your collected data under `database\`, `archive\` and
`config\settings.json` is never touched by the installer beyond
initialization-if-missing.
