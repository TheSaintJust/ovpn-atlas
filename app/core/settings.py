"""Typed settings views over the existing JSON settings file.

The JSON format and behaviour are unchanged; this layer only adds
type-safe, validated access for new services. `Config.get()` remains
the compatibility path for existing code.
"""
from dataclasses import dataclass


def _as_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value, default):
    return value if isinstance(value, bool) else default


@dataclass(frozen=True)
class ScheduleSettings:
    incremental_interval_hours: int = 6
    incremental_start_time: str = "08:00"
    daily_time: str = "03:00"
    weekly_day: str = "SUN"
    weekly_time: str = "04:00"
    in_app_auto_update: bool = True


@dataclass(frozen=True)
class HttpSettings:
    timeout_sec: int = 30
    max_retries: int = 3
    backoff_base_sec: float = 1.0


@dataclass(frozen=True)
class SafetySettings:
    max_file_mb: int = 2
    max_zip_mb: int = 50
    max_zip_entries: int = 5000


@dataclass(frozen=True)
class ProfileSettings:
    max_age_days: int = 0  # 0 = expiry disabled


@dataclass(frozen=True)
class TypedSettings:
    schedule: ScheduleSettings
    http: HttpSettings
    safety: SafetySettings
    profiles: ProfileSettings


def typed_settings(config) -> TypedSettings:
    g = config.get
    return TypedSettings(
        schedule=ScheduleSettings(
            incremental_interval_hours=max(1, _as_int(g("schedule.incremental_interval_hours"), 6)),
            incremental_start_time=str(g("schedule.incremental_start_time", "08:00")),
            daily_time=str(g("schedule.daily_time", "03:00")),
            weekly_day=str(g("schedule.weekly_day", "SUN")).upper(),
            weekly_time=str(g("schedule.weekly_time", "04:00")),
            in_app_auto_update=_as_bool(g("schedule.in_app_auto_update"), True),
        ),
        http=HttpSettings(
            timeout_sec=max(1, _as_int(g("http.timeout_sec"), 30)),
            max_retries=max(0, _as_int(g("http.max_retries"), 3)),
            backoff_base_sec=max(0.0, _as_float(g("http.backoff_base_sec"), 1.0)),
        ),
        safety=SafetySettings(
            max_file_mb=max(1, _as_int(g("safety.max_file_mb"), 2)),
            max_zip_mb=max(1, _as_int(g("safety.max_zip_mb"), 50)),
            max_zip_entries=max(1, _as_int(g("safety.max_zip_entries"), 5000)),
        ),
        profiles=ProfileSettings(
            max_age_days=max(0, _as_int(g("profiles.max_age_days"), 0)),
        ),
    )
