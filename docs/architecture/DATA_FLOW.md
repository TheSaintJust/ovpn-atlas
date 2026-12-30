# Data Flow

## Existing (v1, preserved)

```
Source (VPNGate/local/GitHub/direct/provider)
  → adapter.fetch_entries (conditional) → manifest entries
  → download new/changed bytes only → validator.validate_bytes
  → sha256 → archive/<source>/<name>.<hash8>.ovpn (immutable, if new hash)
           → library database/configurations/<Country>/<Provider>/ (if not invalid)
           → DB: configurations row (per SHA256) + config_sightings attribution
                 + identity_state current pointer (supersede on change)
  → identities absent from a complete listing → status missing (files kept)
  → collection_runs row with stats; source last_checked/last_error updated
Triggers: dashboard button · in-app timer · Task Scheduler (scripts/run_*.ps1)
          · CLI `python -m app.scheduler <incremental|daily|weekly>`
Guards: collector.lock (single runner, stale 2h) · interrupted-run recovery ·
        DB backup before each collection · size limits · ZIP traversal refusal
```

## Target addition: connection flow (Stage E/F, design only)

```
User selects profile in Explorer (ServerQueryService, read-only)
  → ProfileService: resolve current library file + lifecycle state
  → SecurityPolicy.inspect(profile)  ── Block ─► refuse with reasons shown
                                     ├─ Warn ───► explicit user confirmation
                                     └─ Allow ──► ConnectionService.connect
        → CredentialProvider (prompt and/or Credential Manager; never logged)
        → VPNEngine.connect (worker thread) → state events:
            CONNECTING → VERIFYING (mgmt CONNECTED + assigned IP + route/external-IP check)
            → CONNECTED | FAILED(reason) ; RECONNECTING per policy ; DISCONNECTING
        → record outcome on profile (last_connection_at, success/failure counts)
          — profile file bytes are never modified by connecting
Background collection during a connection: collector completes normally;
  it has no reference to the engine (import rule + test). If the identity of
  the connected profile changes mid-session, the new version becomes pending;
  the live session keeps running from the already-loaded config until the
  user disconnects/reconnects — never force-restarted by an update.
```

## Notifications & monitoring flow (target)

Engine/network events → `app/core` event dataclasses → `ConnectionMonitor`
(also polls external IP/DNS per policy) → GUI status + optional Windows toast
via `app/notifications`. Event consumers never block the engine callback thread.
