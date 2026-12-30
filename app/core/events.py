"""Domain events exchanged between services and (later) the GUI.
Producers never call GUI code; events are frozen value objects."""
from dataclasses import dataclass, field

from app.config import now_iso
from app.core.models import ConnectionState


@dataclass(frozen=True)
class ConnectionStateChanged:
    state: ConnectionState
    profile_id: int | None = None
    detail: str = ""
    at: str = field(default_factory=now_iso)


@dataclass(frozen=True)
class ConnectionLogLine:
    text: str
    level: str = "info"
    at: str = field(default_factory=now_iso)


@dataclass(frozen=True)
class JobProgress:
    job: str
    message: str = ""
    fraction: float | None = None
    at: str = field(default_factory=now_iso)


@dataclass(frozen=True)
class JobFinished:
    job: str
    ok: bool
    summary: str = ""
    at: str = field(default_factory=now_iso)


@dataclass(frozen=True)
class NetworkChanged:
    summary: str = ""
    at: str = field(default_factory=now_iso)
