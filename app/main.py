"""OVPN Manager dashboard (Streamlit).

Run with:  streamlit run app/main.py     (or via START.ps1)
The dashboard only collects, organizes and exports files. It never
connects to any VPN endpoint.
"""
import io
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st

from app import collector as collector_mod
from app import reporter, scheduler as scheduler_mod
from app.config import Config
from app import __version__ as APP_VERSION
from app.database import Database
from app.source_manager import HttpClient, load_adapter, load_sources, save_sources, upsert_source_list, remove_source_list, validate_source

PAGES = ["Overview", "Configuration Library", "Source Manager", "Update Scheduler",
         "Validation Results", "Duplicate Report", "Download History", "Settings"]


# -- shared helpers ---------------------------------------------------------
def get_config():
    return Config()


def open_db(cfg):
    return Database(cfg.paths.db_file)


def config_file_path(cfg, row):
    for key in ("library_path", "archive_path"):
        rel = row.get(key) or ""
        if rel:
            p = cfg.paths.root / rel
            if p.exists():
                return p
    return None


def build_zip_bytes(cfg, rows):
    buf = io.BytesIO()
    used = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in rows:
            p = config_file_path(cfg, r)
            if not p:
                continue
            name = p.name
            if name in used:
                name = f"{p.stem}.{r['sha256'][:8]}{p.suffix}"
            used.add(name)
            zf.write(p, arcname=name)
    return buf.getvalue()


def export_to_folder(cfg, db, rows, destination):
    dest = Path(destination)
    if not dest.is_absolute():
        dest = cfg.paths.root / dest
    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    for r in rows:
        p = config_file_path(cfg, r)
        if not p:
            continue
        target = dest / p.name
        if target.exists():
            from app.deduplicator import sha256_file
            if sha256_file(target) != r["sha256"]:
                target = dest / f"{p.stem}.{r['sha256'][:8]}{p.suffix}"
        if not target.exists():
            target.write_bytes(p.read_bytes())
        copied += 1
    if copied:
        db.record_export("folder", str(dest), copied)
    return dest, copied


def run_job(cfg, kind):
    """Run a collection/cleanup job with progress feedback. Returns stats."""
    db = open_db(cfg)
    try:
        if kind == "daily":
            with st.spinner("Running daily cleanup and report..."):
                return scheduler_mod.run_daily_job(cfg, db)
        engine = collector_mod.CollectionEngine(cfg, db)
        with st.spinner(f"Running {kind} collection (this can take a minute)..."):
            return engine.collect(job_type=kind, force=(kind == "weekly"))
    finally:
        db.close()


def show_run_result(stats):
    if not stats:
        return
    bits = []
    for k in ("new", "changed", "duplicate", "unchanged", "invalid", "missing", "fetched"):
        if k in stats:
            bits.append(f"{k}: {stats[k]}")
    st.success("Done — " + ", ".join(bits))
    if stats.get("source_errors"):
        for e in stats["source_errors"]:
            st.error(e)
    if stats.get("config_problems"):
        for e in stats["config_problems"]:
            st.warning(e)


def start_inapp_scheduler(cfg):
    svc = st.session_state.get("inapp_scheduler")
    if svc is None or not (svc.thread and svc.thread.is_alive()):
        svc = scheduler_mod.InAppScheduler(cfg, poll_sec=60)
        svc.start()
        st.session_state["inapp_scheduler"] = svc
    return svc


# -- pages ------------------------------------------------------------------
def page_overview(cfg, db):
    st.header("Overview")
    stats = db.stats()
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total configurations", stats["total"])
    c2.metric("Active", stats["active"])
    c3.metric("New (7 days)", stats["new_last_7d"])
    c4.metric("Invalid", stats["invalid"])
    c5.metric("Duplicates", stats["duplicates"])
    c6.metric("Enabled sources", f"{stats['enabled_sources']}/{stats['total_sources']}")
    last = stats.get("last_successful_update")
    interval = int(cfg.get("schedule.in_app_auto_update", True) and cfg.get("schedule.incremental_interval_hours", 6) or 6)
    nxt = scheduler_mod.next_incremental_run(last, interval) if last else None
    st.caption(f"Last successful update: {last or 'never'}   •   Next incremental (in-app estimate): {nxt or 'after first collection'}   •   "
               f"Missing: {stats['missing']}   •   Superseded: {stats['superseded']}   •   Countries: {stats['countries']} (unknown: {stats['unknown_country']})")
    if st.button("Collect now (incremental)", type="primary"):
        show_run_result(run_job(cfg, "incremental"))
        st.rerun()
    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("By country")
        by_c = db.by_country()
        if by_c:
            st.bar_chart(by_c)
        else:
            st.info("No configurations yet — press Collect now.")
    with col_b:
        st.subheader("By provider")
        by_p = db.by_provider()
        if by_p:
            st.bar_chart(by_p)
        else:
            st.info("No configurations yet — press Collect now.")
    st.subheader("Recent runs")
    runs = db.list_runs(limit=5)
    if runs:
        st.dataframe([{k: r.get(k) for k in ("id", "job_type", "started_at", "finished_at", "status")} for r in runs],
                     width="stretch", hide_index=True)
    else:
        st.info("No collection runs yet.")


def page_library(cfg, db):
    st.header("Configuration Library")
    vals = db.distinct_filter_values()
    f1, f2, f3 = st.columns(3)
    query = f1.text_input("Search filename / hash", key="lib_query")
    countries = f2.multiselect("Country codes", vals["countries"], key="lib_countries")
    providers = f3.multiselect("Providers", vals["providers"], key="lib_providers")
    f4, f5, f6, f7 = st.columns(4)
    source = f4.selectbox("Source", [""] + vals["sources"], key="lib_source")
    vstat = f5.selectbox("Validation", ["", "valid", "warning", "invalid"], key="lib_vstat")
    astat = f6.selectbox("Archive status", ["", "archived", "superseded", "missing"], key="lib_astat")
    sort = f7.selectbox("Sort", ["newest", "oldest", "provider"], key="lib_sort")
    page_size = int(cfg.get("dashboard.page_size", 50) or 50)
    page = st.number_input("Page (1-based)", min_value=1, value=1, key="lib_page")

    rows, total = db.search_configs(
        country=(countries[0] if len(countries) == 1 else ""),
        provider=(providers[0] if len(providers) == 1 else ""),
        source=source, query=query, validation_status=vstat, archive_status=astat,
        sort=sort, limit=page_size, offset=(int(page) - 1) * page_size)
    if len(countries) > 1 or len(providers) > 1:
        rows = [r for r in rows if (not countries or r["country_code"] in countries)
                and (not providers or r["provider"] in providers)]
    st.caption(f"{total} matching configuration(s) (filters for country/provider with 2+ picks apply within the page shown; "
               "use one pick or paging for exhaustive results).")
    display_cols = ["id", "filename", "country_code", "country_name", "provider", "source_name",
                    "validation_status", "archive_status", "first_seen_at", "last_seen_at"]
    if rows:
        st.dataframe([{k: r.get(k, "") for k in display_cols} for r in rows],
                     width="stretch", hide_index=True)
    else:
        st.info("No configurations match. Try Collect now or widen the filters.")

    # --- selection + export ---
    by_id = {r["id"]: r for r in rows}
    options = [r["id"] for r in rows]
    labels = {r["id"]: f"#{r['id']} {r['filename']} ({r['country_code'] or 'Unknown'}, {r['provider']})" for r in rows}
    chosen = st.multiselect("Select configurations on this page to export", options,
                            format_func=lambda i: labels[i], key="lib_chosen")
    selected = [by_id[i] for i in chosen if i in by_id]
    e1, e2, e3 = st.columns(3)
    dest = e1.text_input("Export folder", value=str(cfg.export_default_dir()), key="export_dest")
    if e2.button("Export selected to folder", disabled=not selected):
        folder, n = export_to_folder(cfg, db, selected, dest)
        st.success(f"Exported {n} file(s) to {folder}")
        st.rerun()
    if e3.button("Prepare selected ZIP download", disabled=not selected):
        st.session_state["zip_bytes"] = build_zip_bytes(cfg, selected)
        st.session_state["zip_name"] = f"ovpn-export-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    if st.session_state.get("zip_bytes"):
        st.download_button("Download ZIP", data=st.session_state["zip_bytes"],
                           file_name=st.session_state.get("zip_name", "ovpn-export.zip"),
                           mime="application/zip")
        db.record_export("zip", st.session_state.get("zip_name", ""), len(selected))
        del st.session_state["zip_bytes"]
    m1, m2 = st.columns(2)
    if m1.button("Export page metadata as CSV", disabled=not rows):
        st.download_button("Download CSV", data=reporter.export_metadata_csv(rows),
                           file_name="ovpn-metadata.csv", mime="text/csv")
    if m2.button("Export page metadata as JSON", disabled=not rows):
        st.download_button("Download JSON", data=reporter.export_metadata_json(rows),
                           file_name="ovpn-metadata.json", mime="application/json")

    # --- single config details / individual download ---
    st.subheader("Configuration details")
    detail_id = st.number_input("Configuration ID", min_value=1, value=int(rows[0]["id"]) if rows else 1,
                                key="detail_id")
    found = db.get_configs_by_ids([int(detail_id)])
    if found:
        r = found[0]
        st.json({k: r.get(k) for k in ("id", "filename", "country_code", "country_name", "provider",
                                       "source_name", "identity_key", "sha256", "validation_status",
                                       "archive_status", "archive_path", "library_path", "ping", "speed",
                                       "file_size", "first_seen_at", "last_seen_at")})
        msgs = r.get("validation_messages") or []
        if msgs:
            st.write("Validation messages:")
            for m in msgs:
                st.write(f"- {m}")
        p = config_file_path(cfg, r)
        if p:
            st.download_button(f"Download {r['filename']}", data=p.read_bytes(),
                               file_name=r["filename"], mime="application/octet-stream")
        else:
            st.warning("No library/archive file found on disk for this configuration.")


def page_sources(cfg, db):
    st.header("Source Manager")
    sources, problems = load_sources(cfg.paths)
    for p in problems:
        st.warning(p)
    db.sync_sources(sources)
    if not sources:
        st.info("No sources configured. Add one below.")
    for src in sources:
        key = src["source_key"]
        confirm_key = f"del_confirm_{key}"
        with st.expander(f"{src.get('name')}  [{src['type']}]  key={key}  enabled={src.get('enabled', True)}"):
            st.json({k: v for k, v in src.items()})
            row = db.source_by_key(key)
            if row:
                st.caption(f"DB: last checked {row.get('last_checked_at') or '-'} · "
                           f"last success {row.get('last_success_at') or '-'} · error: {row.get('last_error') or '-'}")
            b1, b2, b3 = st.columns(3)
            if b1.button("Disable" if src.get("enabled", True) else "Enable", key=f"tog_{key}"):
                src["enabled"] = not src.get("enabled", True)
                updated = [s if s["source_key"] != key else src for s in sources]
                save_sources(cfg.paths, updated)
                db.set_source_enabled(key, src["enabled"])
                st.rerun()
            if b2.button("Check source", key=f"chk_{key}"):
                try:
                    http = HttpClient(timeout_sec=int(cfg.get("http.timeout_sec", 30)),
                                      max_retries=int(cfg.get("http.max_retries", 3)))
                    adapter = load_adapter(src, http, cfg.paths.root)
                    with st.spinner("Checking source (listing only, no downloads)..."):
                        info = adapter.check()
                    st.success(f"OK: {info['entries']} entr(ies) found. Warnings: {info['warnings'] or 'none'}")
                except Exception as e:
                    st.error(f"Check failed: {e}")
            st.checkbox("Confirm removal (configs/files are kept)", key=confirm_key)
            if b3.button("Remove source", key=f"del_{key}", disabled=not st.session_state.get(confirm_key)):
                save_sources(cfg.paths, remove_source_list(sources, key))
                db.set_source_enabled(key, False)
                st.success("Source removed from configuration. Collected files and records were kept.")
                st.rerun()

    st.subheader("Add a source")
    with st.form("add_source"):
        name = st.text_input("Name")
        typ = st.selectbox("Type", ["vpngate", "local_directory", "direct_url", "provider_download", "github_repo"])
        url = st.text_input("URL (vpngate / direct_url / provider_download)")
        path = st.text_input("Local folder path (local_directory; relative to project root is OK)")
        repo = st.text_input("GitHub repo owner/name (github_repo)")
        branch = st.text_input("GitHub branch", value="main")
        provider = st.text_input("Provider label (provider_download / optional for others)")
        c_code = st.text_input("Country code, if this source is single-country (optional)")
        c_name = st.text_input("Country name (optional)")
        bundle = st.checkbox("URL is a ZIP bundle")
        enabled = st.checkbox("Enabled", value=True)
        submitted = st.form_submit_button("Add source")
    if submitted:
        new_src = {"name": name, "type": typ, "enabled": enabled}
        if url:
            new_src["url"] = url
        if path:
            new_src["path"] = path
        if repo:
            new_src["repo"] = repo
        if branch and typ == "github_repo":
            new_src["branch"] = branch
        if provider:
            new_src["provider"] = provider
        if c_code:
            new_src["country_code"] = c_code
        if c_name:
            new_src["country_name"] = c_name
        if bundle and typ in ("direct_url", "provider_download"):
            new_src["bundle"] = True
        errs = validate_source(new_src)
        if errs:
            for e in errs:
                st.error(e)
        else:
            updated = upsert_source_list(sources, new_src)
            save_sources(cfg.paths, updated)
            db.sync_sources(updated)
            st.success(f"Source '{new_src.get('name')}' saved.")
            st.rerun()


def page_scheduler(cfg, db):
    st.header("Update Scheduler")
    st.write(f"In-app auto-update: **{'on' if cfg.get('schedule.in_app_auto_update', True) else 'off'}** "
             f"(checked every minute while the dashboard is open; interval {cfg.get('schedule.incremental_interval_hours', 6)}h, "
             f"daily {cfg.get('schedule.daily_time', '03:00')}, weekly {cfg.get('schedule.weekly_day', 'SUN')} {cfg.get('schedule.weekly_time', '04:00')}).")
    st.write("Windows Task Scheduler jobs keep updating while the dashboard is closed:")
    try:
        statuses = scheduler_mod.task_statuses()
        st.dataframe(statuses, width="stretch", hide_index=True)
        registered = any(s.get("exists") for s in statuses)
    except Exception as e:
        st.warning(f"Could not query Task Scheduler: {e}")
        registered = False
    b1, b2, b3, b4 = st.columns(4)
    if b1.button("Register scheduled jobs"):
        results = scheduler_mod.register_tasks(cfg)
        for r in results:
            (st.success if r["ok"] else st.error)(f"{r['task']}: {r['output'] or 'done'}")
        st.rerun()
    if b2.button("Pause all jobs", disabled=not registered):
        for n in scheduler_mod.ALL_TASKS:
            scheduler_mod.set_task_enabled(n, False)
        st.success("Scheduled jobs paused (disabled).")
        st.rerun()
    if b3.button("Resume all jobs", disabled=not registered):
        for n in scheduler_mod.ALL_TASKS:
            scheduler_mod.set_task_enabled(n, True)
        st.success("Scheduled jobs resumed.")
        st.rerun()
    if b4.button("Remove scheduled jobs", disabled=not registered):
        scheduler_mod.unregister_tasks()
        st.success("Scheduled jobs removed.")
        st.rerun()
    st.subheader("Run a job now")
    j1, j2, j3 = st.columns(3)
    if j1.button("Run incremental now"):
        show_run_result(run_job(cfg, "incremental")); st.rerun()
    if j2.button("Run daily cleanup now"):
        show_run_result(run_job(cfg, "daily")); st.rerun()
    if j3.button("Run weekly reconciliation now"):
        show_run_result(run_job(cfg, "weekly")); st.rerun()
    if registered and st.button("Trigger incremental via Task Scheduler"):
        r = scheduler_mod.run_task_now(scheduler_mod.TASK_INCREMENTAL)
        (st.success if r["ok"] else st.error)(r["output"] or "triggered")


def page_validation(cfg, db):
    st.header("Validation Results")
    status = st.selectbox("Validation status", ["valid", "warning", "invalid"], key="val_status")
    rows, total = db.search_configs(validation_status=status, limit=100)
    st.caption(f"{total} configuration(s) with status '{status}'.")
    if rows:
        st.dataframe([{k: r.get(k, "") for k in ("id", "filename", "country_code", "provider", "validation_status")}
                      for r in rows], width="stretch", hide_index=True)
        pick = st.selectbox("Inspect a configuration", [r["id"] for r in rows],
                            format_func=lambda i: f"#{i} " + next(r["filename"] for r in rows if r["id"] == i))
        found = db.get_configs_by_ids([pick])
        if found:
            for m in (found[0].get("validation_messages") or []) or ["No validation messages."]:
                st.write(f"- {m}")
    else:
        st.info("None with this status.")


def page_duplicates(cfg, db):
    st.header("Duplicate Report")
    report = db.duplicate_report()
    st.caption(f"{len(report)} configuration(s) seen from more than one source/server. "
               "Exact duplicates are stored once; every source attribution is kept below.")
    for r in report:
        with st.expander(f"#{r['id']} {r['filename']} — {r['sightings']} sighting(s) — sha {str(r['sha256'])[:12]}..."):
            for s in r["sightings_detail"]:
                st.write(f"- {s.get('source_key')} · {s.get('server_name')} · {s.get('seen_at')}")
    if not report:
        st.info("No duplicates recorded yet.")


def page_history(cfg, db):
    st.header("Download History")
    st.subheader("Collection runs")
    runs = db.list_runs(limit=100)
    if runs:
        st.dataframe([{k: r.get(k) for k in ("id", "job_type", "started_at", "finished_at", "status", "error")}
                      for r in runs], width="stretch", hide_index=True)
        for r in runs[:10]:
            if r.get("stats"):
                with st.expander(f"Run #{r['id']} details"):
                    st.json(r["stats"])
    else:
        st.info("No runs yet.")
    st.subheader("Exports")
    exports = db.list_exports(limit=100)
    if exports:
        st.dataframe(exports, width="stretch", hide_index=True)
    else:
        st.info("No exports yet.")


def page_settings(cfg, db):
    st.header("Settings")
    with st.form("settings_form"):
        interval = st.number_input("Incremental interval (hours)", min_value=1, max_value=168,
                                   value=int(cfg.get("schedule.incremental_interval_hours", 6)))
        in_app = st.checkbox("In-app auto-update while dashboard is open",
                             value=bool(cfg.get("schedule.in_app_auto_update", True)))
        daily_time = st.text_input("Daily cleanup time (HH:MM)", value=str(cfg.get("schedule.daily_time", "03:00")))
        weekly_day = st.text_input("Weekly reconciliation day (MON..SUN)", value=str(cfg.get("schedule.weekly_day", "SUN")))
        weekly_time = st.text_input("Weekly time (HH:MM)", value=str(cfg.get("schedule.weekly_time", "04:00")))
        keep_backups = st.number_input("Database backups to keep", min_value=0, max_value=100,
                                       value=int(cfg.get("retention.db_backups", 10)))
        timeout = st.number_input("HTTP timeout (seconds)", min_value=5, max_value=300,
                                  value=int(cfg.get("http.timeout_sec", 30)))
        retries = st.number_input("HTTP retries", min_value=0, max_value=10,
                                  value=int(cfg.get("http.max_retries", 3)))
        page_size = st.number_input("Library page size", min_value=10, max_value=1000,
                                    value=int(cfg.get("dashboard.page_size", 50)))
        export_folder = st.text_input("Default export folder", value=str(cfg.get("export.default_folder", "exports")))
        saved = st.form_submit_button("Save settings")
    if saved:
        cfg.set("schedule.incremental_interval_hours", int(interval))
        cfg.set("schedule.in_app_auto_update", bool(in_app))
        cfg.set("schedule.daily_time", daily_time)
        cfg.set("schedule.weekly_day", weekly_day.upper())
        cfg.set("schedule.weekly_time", weekly_time)
        cfg.set("retention.db_backups", int(keep_backups))
        cfg.set("http.timeout_sec", int(timeout))
        cfg.set("http.max_retries", int(retries))
        cfg.set("dashboard.page_size", int(page_size))
        cfg.set("export.default_folder", export_folder)
        cfg.save()
        st.success("Settings saved. Note: re-register Task Scheduler jobs for interval/time changes to apply there too.")
        st.rerun()
    st.subheader("Storage")
    st.json({"project_root": str(cfg.paths.root), "database": str(cfg.paths.db_file),
             "configurations_library": str(cfg.paths.configurations_dir),
             "archive": str(cfg.paths.archive_dir), "logs": str(cfg.paths.logs_dir),
             "reports": str(cfg.paths.reports_dir)})
    b1, b2 = st.columns(2)
    if b1.button("Backup database now"):
        dest = cfg.paths.backups_dir / f"ovpn-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
        db.backup(dest)
        st.success(f"Backup written: {dest}")
    if b2.button("Run database integrity check"):
        result = db.integrity_check()
        (st.success if result == "ok" else st.error)(f"Integrity check: {result}")


def main_app():
    icon_path = Path(__file__).resolve().parent.parent / "assets" / "icon.png"
    st.set_page_config(page_title="OVPN Atlas", page_icon=str(icon_path) if icon_path.exists() else "🧭",
                       layout="wide")
    try:
        if icon_path.exists():
            st.logo(str(icon_path))
    except Exception:
        pass
    cfg = get_config()
    start_inapp_scheduler(cfg)
    st.sidebar.title("OVPN Atlas")
    page = st.sidebar.radio("Section", PAGES)
    st.sidebar.caption(f"v{APP_VERSION} · Storage: {cfg.paths.root}")
    st.sidebar.caption("Collects and organizes only — never connects to VPN servers.")
    if st.sidebar.button("Collect now"):
        show_run_result(run_job(cfg, "incremental"))
        st.rerun()
    db = open_db(cfg)
    try:
        if page == "Overview":
            page_overview(cfg, db)
        elif page == "Configuration Library":
            page_library(cfg, db)
        elif page == "Source Manager":
            page_sources(cfg, db)
        elif page == "Update Scheduler":
            page_scheduler(cfg, db)
        elif page == "Validation Results":
            page_validation(cfg, db)
        elif page == "Duplicate Report":
            page_duplicates(cfg, db)
        elif page == "Download History":
            page_history(cfg, db)
        elif page == "Settings":
            page_settings(cfg, db)
    finally:
        db.close()


if __name__ == "__main__":
    main_app()
