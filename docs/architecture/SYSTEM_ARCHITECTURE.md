# Target Architecture — OVPN Atlas Desktop (Stage B)

Status: **proposed by Chief Engineer, pending Stage C contracts approval.**
Governing rules: preserve the working collection engine; one authoritative
interface spec (`INTERFACE_CONTRACTS.md`); UI never touches the database or
subprocesses directly; collector never controls the VPN engine; security
policy gates eligibility before any connection.

## Layers

```
┌──────────────────────────────────────────────────────────────┐
│ PySide6 Desktop UI (app/gui)                                 │
│  Dashboard · Server Explorer · Connection · Library ·        │
│  Sources · Scheduler · History · Security · Settings · Logs  │
│  Talks only to services via contracts. Workers off-thread.   │
├──────────────────────────────────────────────────────────────┤
│ Service layer                                                │
│  ConnectionService (app/vpn)   ProfileService (profile_mgr)  │
│  ServerQueryService (server_manager)  SecurityPolicy (security)│
│  BackgroundJobs (background)   Notifications (notifications) │
│  NetworkMonitor (network_monitor)  CredentialStore (security)│
├──────────────────────────────────────────────────────────────┤
│ Engines & infrastructure (existing, preserved)               │
│  Collector + adapters (sources/) · SQLite (database.py)      │
│  Validator · Deduplicator · Scheduler/Task Scheduler         │
│  OpenVPN engine adapter (app/vpn) — locally installed engine │
└──────────────────────────────────────────────────────────────┘
        ▲                                   ▲
        │ profiles (files + metadata)       │ status/logs only
   Profile Library/Archive            OpenVPN engine process/service
```

## Module responsibilities (new packages)

| Package | Owns | Must never |
|---|---|---|
| `app/core` | Shared typed models, domain events, exception hierarchy, composition root (`service_registry`) | Contain I/O or UI |
| `app/gui` | PySide6 windows/pages/components/themes, worker bridges | Open SQLite directly; spawn engine processes; run collection on UI thread |
| `app/vpn` | Engine interface + adapters, connection state machine, connection service, monitor, auth prompts, process management | Modify the profile archive; write credentials anywhere but CredentialStore |
| `app/profile_manager` | Profile lifecycle (discovered→downloaded→validated→eligible→selected→outcome), expiry, freshness, last-connection history, archive/library storage extracted from collector | Connect to anything |
| `app/server_manager` | Read-side search/filter/sort/pagination + candidate ranking (ping/speed/freshness/last-success) for the Explorer | Mutate profiles or connections |
| `app/network_monitor` | OS network state: interfaces, routes, assigned VPN IP, external IP, DNS/IPv6 diagnostics, link-change events | Change routes/firewall (kill-switch is Security's, separate) |
| `app/security` | Risk inspection (extends validator), trust policy, credential store, log redaction, kill-switch controller (deferred) | Display indicators without tests behind them |
| `app/background` | Cancellable, observable job runner wrapping existing scheduler/collector; pause/resume/cancel; progress events | Terminate or restart an active VPN connection |
| `app/notifications` | Windows toast/tray notification abstraction | Block on notification failure |

## Deployment modes (unchanged headless reliability)

1. **Desktop app** (`OvpnAtlas.exe` → PySide6 GUI): full experience.
2. **Headless collector** (existing `app.scheduler` CLI + Task Scheduler):
   continues while the GUI is closed; collection jobs can never touch the
   VPN engine (enforced by import rules + a test).
3. **Streamlit dashboard** (`main.py`): retained during transition for
   continuity; deprecated once the desktop passes its exit criteria.
   No new features are added to it after Stage F starts.

## Data & processes

- SQLite remains authoritative for metadata; `.ovpn` bytes live in
  `archive/` (immutable versions) and `database/configurations/` (library).
- The VPN engine runs as its own process/service boundary owned by
  `app/vpn/process_manager`; the GUI holds no engine handles.
- Background collection in the desktop uses the same `CollectionEngine`
  and collector lock as the headless jobs — one engine, many triggers.
- DB schema evolves additively via versioned migrations with a
  backup-before-migrate rule (ADR-006).

## Cross-cutting standards

Type hints on all new public interfaces · structured logging with secret
redaction · central `AtlasError` hierarchy · settings remain JSON-driven ·
no module may import `app.gui`; the existing import graph stays acyclic:
`core ← {profile_manager, server_manager, security, network_monitor, vpn, background} ← gui`.
