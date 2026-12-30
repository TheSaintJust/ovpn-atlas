# Component Map (existing system, Stage A evidence)

## Import/dependency graph (existing)

```
app/main.py (Streamlit pages)
  ├─ app/collector.py ── app/source_manager.py ── sources/adapters/*.py
  │     ├─ app/validator.py        (pure)
  │     ├─ app/deduplicator.py     (pure)
  │     ├─ app/categorizer.py      (pure)
  │     └─ app/database.py ── app/config.py
  ├─ app/scheduler.py ── app/collector.py, app/reporter.py, app/database.py
  ├─ app/reporter.py ── app/database.py
  └─ app/database.py (search/stats/exports used by every page)
sources/adapters/*.py ── adapters/base.py, app.deduplicator (vpngate only)
launcher.py ── .venv Streamlit subprocess (no app imports)
```

## Key existing contracts (preserve)

| Contract | Location | Notes for desktop reuse |
|---|---|---|
| `CollectionEngine.collect(job_type, force, source_keys) -> stats` | `app/collector.py:162` | Desktop background jobs call this unchanged |
| `Database.ingest(record, sighting) -> (id, outcome)` | `app/database.py:240` | ProfileService wraps, does not replace |
| `Database.search_configs(...) -> (rows, total)` | `app/database.py:375` | ServerQueryService builds on this |
| `validate_bytes(data, filename, siblings) -> ValidationResult` | `app/validator.py:131` | Security inspection extends its output |
| `HttpClient.get(...)` conditional/retry | `app/source_manager.py` | All adapters share it |
| Adapter protocol (`fetch_entries/download/check`) | `sources/adapters/base.py` | Profile Intelligence extends, not replaces |
| Scheduler due-logic + Task Scheduler CLI | `app/scheduler.py:178` | Background package wraps these |
| `record_export/list_exports`, run history | `app/database.py` | Connection history will mirror this pattern (new table) |

## Known coupling hotspots

- `collector.py` also owns archive/library file storage (`_store_archive/_store_library`) → extract to ProfileService storage in Stage D.
- `main.py` page functions call `run_job` synchronously → desktop uses background workers (Stage F).
- `source_manager.load_adapter` mutates `sys.path` and imports top-level `adapters.*` → Stage C package move with shim (TD-01).
