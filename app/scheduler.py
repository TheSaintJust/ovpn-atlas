"""Scheduling: in-app due-checks plus Windows Task Scheduler persistence.

Jobs:
- incremental: collect new/changed configs (default every 6 hours)
- daily:       database backup pruning, integrity check, daily report
- weekly:      full reconciliation (force re-check, ignore conditionals)

Overlapping runs are prevented by the collector lock file.
"""
import csv
import io
import json
import logging
import subprocess
import threading
from datetime import datetime, time, timedelta, timezone

from app.config import Config, parse_iso
from app.database import Database

log = logging.getLogger("ovpn.scheduler")

TASK_INCREMENTAL = "OVPN Manager Incremental"
TASK_DAILY = "OVPN Manager Daily Cleanup"
TASK_WEEKLY = "OVPN Manager Weekly Reconciliation"
ALL_TASKS = (TASK_INCREMENTAL, TASK_DAILY, TASK_WEEKLY)
WEEKDAYS = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}
COLLECT_JOB_TYPES = ("incremental", "weekly")


# -- due logic (pure, unit-testable) --------------------------------------
def _parse_hhmm(value, default=(3, 0)):
    try:
        h, m = str(value).split(":")[:2]
        return int(h), int(m)
    except Exception:
        return default


def is_due(last_iso, interval_hours, now_dt):
    if interval_hours <= 0:
        return False
    last = parse_iso(last_iso)
    if last is None:
        return True
    return (now_dt - last) >= timedelta(hours=interval_hours)


def daily_due(last_iso, now_dt, at="03:00"):
    last = parse_iso(last_iso)
    if last is not None and last.date() == now_dt.date():
        return False
    h, m = _parse_hhmm(at)
    return now_dt.time() >= time(h, m)


def weekly_due(last_iso, now_dt, weekday="SUN", at="04:00"):
    target = WEEKDAYS.get(str(weekday).upper()[:3], 6)
    days_back = (now_dt.weekday() - target) % 7
    due_date = (now_dt - timedelta(days=days_back)).date()
    h, m = _parse_hhmm(at)
    due_at = datetime.combine(due_date, time(h, m), tzinfo=timezone.utc)
    if now_dt < due_at:
        return False
    last = parse_iso(last_iso)
    return last is None or last < due_at


def next_incremental_run(last_iso, interval_hours):
    last = parse_iso(last_iso)
    if last is None:
        return None
    return (last + timedelta(hours=interval_hours)).isoformat().replace("+00:00", "Z")


# -- job runners -------------------------------------------------------------
def run_daily_job(config, db):
    from app import reporter
    run_id = db.start_run("daily")
    try:
        stats = reporter.daily_cleanup(config, db)
        db.finish_run(run_id, "success", stats)
        return stats
    except Exception as e:
        db.finish_run(run_id, "failed", {}, error=str(e))
        raise


def _default_runner(config, kind):
    db = Database(config.paths.db_file)
    try:
        if kind == "daily":
            return run_daily_job(config, db)
        from app.collector import CollectionEngine
        engine = CollectionEngine(config, db)
        if kind == "weekly":
            return engine.collect(job_type="weekly", force=True)
        return engine.collect(job_type="incremental")
    finally:
        db.close()


class SchedulerService:
    """Decides what is due right now. Runner is injectable for tests."""

    def __init__(self, config, runner=None):
        self.config = config
        self._runner = runner or (lambda kind: _default_runner(self.config, kind))

    def tick(self, now_dt=None):
        now_dt = now_dt or datetime.now(timezone.utc)
        cfg = Config(self.config.paths.root)  # fresh settings each tick
        if not cfg.get("schedule.in_app_auto_update", True):
            return []
        ran = []
        db = Database(cfg.paths.db_file)
        try:
            finished = ("success", "partial", "failed")
            interval = int(cfg.get("schedule.incremental_interval_hours", 6) or 0)
            if is_due(db.last_run_at(COLLECT_JOB_TYPES, finished), interval, now_dt):
                self._runner("incremental")
                ran.append("incremental")
            if daily_due(db.last_run_at(("daily",), finished), now_dt,
                         cfg.get("schedule.daily_time", "03:00")):
                self._runner("daily")
                ran.append("daily")
            if weekly_due(db.last_run_at(("weekly",), finished), now_dt,
                          cfg.get("schedule.weekly_day", "SUN"), cfg.get("schedule.weekly_time", "04:00")):
                self._runner("weekly")
                ran.append("weekly")
        finally:
            db.close()
        return ran


class InAppScheduler:
    def __init__(self, config, poll_sec=60):
        self.config = config
        self.poll_sec = poll_sec
        self.service = SchedulerService(config)
        self._stop = threading.Event()
        self.thread = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return self.thread
        self.thread = threading.Thread(target=self._loop, daemon=True, name="ovpn-inapp-scheduler")
        self.thread.start()
        return self.thread

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(self.poll_sec):
            try:
                ran = self.service.tick()
                if ran:
                    log.info("In-app scheduler ran: %s", ran)
            except Exception:
                log.exception("In-app scheduler tick failed")


# -- Windows Task Scheduler ---------------------------------------------------
def _ps_script(root, name):
    return str(root / "scripts" / name)


def _tr_for_script(root, script_name):
    return f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{_ps_script(root, script_name)}"'


def _run_cmd(args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=120)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def register_tasks(config):
    root = config.paths.root
    interval = int(config.get("schedule.incremental_interval_hours", 6) or 6)
    start = str(config.get("schedule.incremental_start_time", "08:00"))
    specs = [
        (TASK_INCREMENTAL, _tr_for_script(root, "run_incremental.ps1"),
         ["/SC", "HOURLY", "/MO", str(max(1, interval)), "/ST", start]),
        (TASK_DAILY, _tr_for_script(root, "run_daily.ps1"),
         ["/SC", "DAILY", "/ST", str(config.get("schedule.daily_time", "03:00"))]),
        (TASK_WEEKLY, _tr_for_script(root, "run_weekly.ps1"),
         ["/SC", "WEEKLY", "/D", str(config.get("schedule.weekly_day", "SUN")).upper()[:3],
          "/ST", str(config.get("schedule.weekly_time", "04:00"))]),
    ]
    results = []
    for name, tr, when in specs:
        rc, out = _run_cmd(["schtasks", "/Create", "/TN", name, "/TR", tr, *when, "/F"])
        results.append({"task": name, "ok": rc == 0, "output": out})
        log.info("Register %s -> rc=%s %s", name, rc, out)
    return results


def unregister_tasks():
    results = []
    for name in ALL_TASKS:
        rc, out = _run_cmd(["schtasks", "/Delete", "/TN", name, "/F"])
        results.append({"task": name, "ok": rc == 0 or "cannot find" in out.lower(), "output": out})
    return results


def query_task(name):
    rc, out = _run_cmd(["schtasks", "/Query", "/TN", name, "/V", "/FO", "CSV"])
    if rc != 0:
        return {"task": name, "exists": False}
    try:
        rows = list(csv.DictReader(io.StringIO(out)))
        row = rows[0] if rows else {}
    except Exception:
        row = {}

    def pick(*keys):
        for k in keys:
            for actual in row:
                if actual and actual.lower() == k.lower() and row[actual]:
                    return row[actual]
        return ""

    return {"task": name, "exists": True,
            "status": pick("Status"), "last_run": pick("Last Run Time"),
            "next_run": pick("Next Run Time"), "last_result": pick("Last Result")}


def set_task_enabled(name, enabled):
    rc, out = _run_cmd(["schtasks", "/Change", "/TN", name, "/ENABLE" if enabled else "/DISABLE"])
    return {"task": name, "ok": rc == 0, "output": out}


def run_task_now(name):
    rc, out = _run_cmd(["schtasks", "/Run", "/TN", name])
    return {"task": name, "ok": rc == 0, "output": out}


def task_statuses():
    return [query_task(n) for n in ALL_TASKS]


# -- CLI -----------------------------------------------------------------------
def _setup_logging(config):
    config.paths.logs_dir.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(config.paths.logs_dir / "scheduler.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers = [handler, logging.StreamHandler()]
    root.setLevel(logging.INFO)


def main(argv=None):
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else "incremental"
    config = Config()
    config.paths.ensure_dirs()
    _setup_logging(config)

    if command in ("incremental", "daily", "weekly"):
        db = Database(config.paths.db_file)
        try:
            if command == "daily":
                stats = run_daily_job(config, db)
            else:
                from app.collector import CollectionEngine
                engine = CollectionEngine(config, db)
                stats = engine.collect(job_type=command, force=(command == "weekly"))
        except Exception as e:
            print(f"{command} failed: {e}")
            return 1
        finally:
            db.close()
        print(json.dumps(stats, indent=2, default=str))
        return 2 if stats.get("status") == "partial" or stats.get("source_errors") else 0

    if command == "register-tasks":
        results = register_tasks(config)
        print(json.dumps(results, indent=2))
        return 0 if all(r["ok"] for r in results) else 1
    if command == "unregister-tasks":
        print(json.dumps(unregister_tasks(), indent=2))
        return 0
    if command == "task-status":
        print(json.dumps(task_statuses(), indent=2))
        return 0
    print(f"Unknown command: {command} (expected incremental|daily|weekly|register-tasks|unregister-tasks|task-status)")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
