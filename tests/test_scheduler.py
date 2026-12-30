from datetime import datetime, timezone

from app.database import Database
from app.scheduler import SchedulerService, daily_due, is_due, weekly_due


def _finished_run(db, job_type, finished_iso):
    run_id = db.start_run(job_type)
    db.conn.execute("UPDATE collection_runs SET finished_at=?, status='success' WHERE id=?",
                    (finished_iso, run_id))
    db.conn.commit()


def test_due_logic():
    now = datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)  # Monday
    assert is_due(None, 6, now) is True
    assert is_due("2026-01-05T00:00:00Z", 6, now) is True
    assert is_due("2026-01-05T09:00:00Z", 6, now) is False
    assert daily_due("2026-01-04T03:05:00Z", now, "03:00") is True
    assert daily_due("2026-01-05T03:05:00Z", now, "03:00") is False
    assert daily_due(None, datetime(2026, 1, 5, 2, 0, tzinfo=timezone.utc), "03:00") is False
    # weekly target Sunday 2026-01-04 04:00
    assert weekly_due("2026-01-03T05:00:00Z", now, "SUN", "04:00") is True
    assert weekly_due("2026-01-04T05:00:00Z", now, "SUN", "04:00") is False
    assert weekly_due(None, datetime(2026, 1, 4, 2, 0, tzinfo=timezone.utc), "SUN", "04:00") is False


def test_tick_runs_only_due_jobs(project):
    db = Database(project.paths.db_file)
    _finished_run(db, "incremental", "2026-01-05T00:00:00Z")  # 10h ago -> due
    _finished_run(db, "daily", "2026-01-05T03:05:00Z")        # today -> not due
    _finished_run(db, "weekly", "2026-01-04T05:00:00Z")       # after this week's slot -> not due
    db.close()
    ran = []
    service = SchedulerService(project, runner=lambda kind: ran.append(kind) or {})
    now = datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)
    assert service.tick(now) == ["incremental"]
    assert ran == ["incremental"]


def test_tick_respects_pause_setting(project):
    project.set("schedule.in_app_auto_update", False)
    project.save()
    ran = []
    service = SchedulerService(project, runner=lambda kind: ran.append(kind) or {})
    assert service.tick(datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)) == []
    assert ran == []
