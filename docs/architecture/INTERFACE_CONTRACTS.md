# Interface Contracts (normative — Stage C to implement against this)

Status: **v1 contracts for the desktop programme.** Changing a contract
requires an ADR entry in `DECISIONS.md` and Chief Engineer approval.
Signatures below are the agreed shapes (Python, type-hinted); bodies do
not exist yet and must not be stubbed with fake behaviour.

## 1. Core models (`app/core/models.py`)

```python
ProfileState(Enum): DISCOVERED, DOWNLOADED, VALIDATED, ELIGIBLE  # lifecycle
ConnectionOutcome(Enum): CONNECTED, FAILED, DISCONNECTED         # recorded results
TrustTier(Enum): UNKNOWN, USER_TRUSTED                            # anything else is UNKNOWN

@dataclass(frozen=True)
class ProfileSummary:        # read model for Explorer/Library (no file bytes)
    config_id: int; identity_key: str; filename: str
    country_code: str; country_name: str; provider: str
    source_key: str; validation_status: str; archive_status: str
    lifecycle: ProfileState; trust: TrustTier
    first_seen_at: str; last_seen_at: str
    last_connection_at: str | None; connection_successes: int; connection_failures: int
    ping: int; speed: int; sha256: str

@dataclass(frozen=True)
class ConnectionInfo:
    state: ConnectionState; profile_id: int | None; identity_key: str
    assigned_ip: str = ""           # tunnel IP when the engine reports it
    external_ip: str = ""           # observed public IP while connected
    connected_since: str | None = None
    bytes_in: int = 0; bytes_out: int = 0
    last_error: str = ""            # human-actionable, secret-free
```

Events (`app/core/events.py`): frozen dataclasses `ConnectionStateChanged`,
`ConnectionLogLine(text, level, at)`, `JobProgress(job, frac|None, message)`,
`JobFinished(job, ok, summary)`, `NetworkChanged(summary)`.
Consumers receive events; producers never call GUI code.

Exceptions (`app/core/exceptions.py`): `AtlasError` base;
`ProfileNotFound`, `ProfileBlockedByPolicy(reasons)`, `EngineUnavailable`,
`EngineError`, `AuthenticationFailed`, `ConnectionTimeout`, `JobCancelled`,
`CredentialStoreError`. GUI maps these to actionable messages; no bare
`except Exception` swallowing in services.

## 2. Profile lifecycle (`app/profile_manager`)

States are **derived**, stored additively (migration): a config is
`DOWNLOADED` when archived; `VALIDATED` when validation_status ∈ {valid, warning}
and (for warnings) risk inspection has run; `ELIGIBLE` only when
SecurityPolicy returns Allow/Warn-acknowledged for this user today.
`SELECTED/CONNECTED/FAILED` are connection outcomes, recorded on the profile,
not lifecycle states. Invalid or blocked profiles are never eligible.
Expiry: profiles not seen within `profile_max_age_days` (setting, default off)
drop to non-eligible until re-seen; the record is kept.

Key operations:

```python
class ProfileService:
    def get(self, config_id: int) -> ProfileSummary | None
    def current_file(self, config_id: int) -> Path        # library path, must exist
    def record_connection_outcome(self, config_id, outcome, at) -> None
    def set_trust(self, config_id: int, tier: TrustTier) -> None   # user action only
```

## 3. Security policy (`app/security`) — runs before eligibility

```python
class PolicyDecision(Enum): ALLOW, WARN, BLOCK
@dataclass(frozen=True)
class InspectionReport:
    decision: PolicyDecision; reasons: tuple[str, ...]; checked_at: str

class SecurityPolicy:
    def inspect(self, profile: ProfileSummary, data: bytes) -> InspectionReport
```

Default policy (v1, documented in `docs/security/SECURITY_POLICY.md`):
validation `invalid` → BLOCK; exec directives (`up/down/plugin/script-security/
route-up/ipchange`) → BLOCK unless the user has explicitly trusted this exact
SHA256; external cert/key references → WARN; `auth-user-pass` requirement → WARN
(credentials needed); unknown source → WARN on first connect per identity.
A WARN requires a one-time explicit user confirmation naming the SHA256;
the confirmation is recorded (config id + sha + timestamp), never the config bytes.

## 4. Credential store (`app/security/credentials.py`)

```python
class CredentialStore(Protocol):
    def set(self, target: str, username: str, secret: str) -> None   # user opt-in only
    def get(self, target: str) -> tuple[str, str] | None
    def delete(self, target: str) -> None
```
Windows implementation backed by Windows Credential Manager
(target prefix `OvpnAtlas:<identity_key>`). Secrets never enter SQLite,
settings.json, logs, or exception messages. Absence of a stored credential
means the connection flow prompts at connect time.

## 5. VPN engine (`app/vpn/engine_interface.py`)

```python
class ConnectionState(Enum):
    DISCONNECTED, PROFILE_CHECK, AUTHENTICATION, CONNECTING,
    VERIFYING, CONNECTED, RECONNECTING, DISCONNECTING, FAILED

class VPNEngine(Protocol):
    def connect(self, profile_path: Path, credentials: CredentialPrompt | None,
                options: ConnectionOptions,
                on_event: Callable[[object], None]) -> None   # called from worker thread
    def disconnect(self) -> None                                # idempotent
    def get_status(self) -> ConnectionInfo
    def get_logs(self, limit: int = 200) -> list[ConnectionLogLine]
```
Rules: `connect` returns only after the terminal state for the attempt
(CONNECTED after verification, or FAILED with reason). **Process start is
never reported as CONNECTED**: CONNECTED requires engine-reported tunnel-up
**plus** verification (assigned IP present and/or external IP differs from the
pre-connect baseline, per `ConnectionOptions.verify_level`); anything less is
`VERIFYING`/`FAILED(unverified)`. Engine adapters must not read/write the
profile archive (path is handed to them read-only by ConnectionService).
`ConnectionOptions`: timeout_sec, reconnect policy (off | immediate-once |
bounded-backoff with max attempts), verify_level, allow_warnings (from policy).

`ConnectionService` (app/vpn/connection_service.py) orchestrates:
load profile → SecurityPolicy → credentials → engine.connect →
record outcome (ProfileService) → monitor thread (bytes/state/external-IP)
→ notifications. It is the **only** caller of engine adapters.

## 6. Background jobs (`app/background`)

```python
class JobKind(Enum): COLLECT_INCREMENTAL, COLLECT_WEEKLY, DAILY_CLEANUP
class JobHandle(Protocol):
    def cancel(self) -> None; def done(self) -> bool
class BackgroundJobs:
    def submit(self, kind: JobKind, on_event) -> JobHandle   # worker thread/process
    def pause(self, kind) / resume(self, kind)
```
Jobs wrap the existing `CollectionEngine.collect` / `run_daily_job` unchanged
and the existing collector lock. Cancellation is cooperative between entries;
a cancelled collect finishes the current entry, marks the run `cancelled`,
and never leaves partial files (atomic writes already guarantee this).
Background jobs have **no reference** to the VPN engine (enforced by test).

## 7. Network monitor (`app/network_monitor`)

Read-only diagnostics: `snapshot() -> NetworkSnapshot` (interfaces, default
routes v4/v6, DNS servers, external IPv4/IPv6), `check_leaks(baseline) ->
LeakReport(dns_ok, ipv6_ok, external_ip_changed, notes)`. Diagnostics are
reported as observed facts with timestamps — UI must not label them
"protected" unless the corresponding check passed in this session.

## 8. Server query (`app/server_manager`)

```python
class ServerQueryService:
    def search(self, *, country_codes=(), providers=(), source_keys=(),
               text="", validation="", lifecycle=None, sort=Sort.NEWEST,
               limit=50, offset=0) -> tuple[list[ProfileSummary], int]
```
Read-only over `Database.search_configs`; adds lifecycle/trust fields and
candidate ranking (freshness, ping, last-connection success) for the Explorer.

## 9. Notifications (`app/notifications`)

`notify(title, message, kind)` — Windows toast when available, tray/no-op
fallback; failures are logged and swallowed **by design at this boundary only**.

## 10. Database migration contract

`PRAGMA user_version` monotonically increases; every migration runs inside a
transaction **after** a verified backup; additive tables/columns only in
minor releases; destructive changes require a major version + restore drill.
GUI/background/engine threads each open their own SQLite connection
(WAL + `busy_timeout=5000`).
