"""Shared domain models (INTERFACE_CONTRACTS §1). Frozen read models."""
from dataclasses import dataclass
from enum import Enum


class ProfileState(Enum):
    DISCOVERED = "discovered"    # identified by a source, content not (fully) stored
    DOWNLOADED = "downloaded"    # bytes archived, validation pending/failed
    VALIDATED = "validated"      # syntax + risk inspection completed, not yet eligible
    ELIGIBLE = "eligible"        # meets policy for a connection attempt


class TrustTier(Enum):
    UNKNOWN = "unknown"
    USER_TRUSTED = "user_trusted"  # explicitly trusted by the user (per profile)


class PolicyDecision(Enum):
    ALLOW = "allow"
    WARN = "warn"
    BLOCK = "block"


class ConnectionOutcome(Enum):
    CONNECTED = "connected"
    FAILED = "failed"
    DISCONNECTED = "disconnected"


class ConnectionState(Enum):
    DISCONNECTED = "disconnected"
    PROFILE_CHECK = "profile_check"
    AUTHENTICATION = "authentication"
    CONNECTING = "connecting"
    VERIFYING = "verifying"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    DISCONNECTING = "disconnecting"
    FAILED = "failed"


@dataclass(frozen=True)
class ProfileSummary:
    config_id: int
    identity_key: str
    filename: str
    country_code: str = ""
    country_name: str = ""
    provider: str = ""
    source_key: str = ""
    validation_status: str = ""
    archive_status: str = ""
    lifecycle: ProfileState = ProfileState.DOWNLOADED
    trust: TrustTier = TrustTier.UNKNOWN
    sha256: str = ""
    first_seen_at: str = ""
    last_seen_at: str = ""
    last_connection_at: str | None = None
    connection_successes: int = 0
    connection_failures: int = 0
    ping: int = 0
    speed: int = 0

    @property
    def nation_label(self) -> str:
        if self.country_name and self.country_code:
            return f"{self.country_name} ({self.country_code})"
        return self.country_code or self.country_name or "Unknown"


@dataclass(frozen=True)
class ConnectionInfo:
    state: ConnectionState
    profile_id: int | None = None
    identity_key: str = ""
    assigned_ip: str = ""
    external_ip: str = ""
    connected_since: str | None = None
    bytes_in: int = 0
    bytes_out: int = 0
    last_error: str = ""
