# Agent Assignments (Chief Engineer programme board)

Branches: `develop` (integration) ← `feature/<scope>` · `main` gets
verified releases only. No agent edits another's modules; shared-contract
changes need an ADR + Chief Engineer approval.

| Agent | Scope | Deliverables | Acceptance criteria | Depends on | Branch |
|---|---|---|---|---|---|
| 01 Repository & Architecture | Audit, ADRs, contracts, docs | This pack: REPOSITORY_AUDIT, SYSTEM_ARCHITECTURE, COMPONENT_MAP, DATA_FLOW, INTERFACE_CONTRACTS, DECISIONS | Every existing module inventoried; tests baseline recorded; no duplicate engine proposed | — | `feature/architecture` |
| 02 Profile Intelligence | Discovery, lifecycle, source health | ProfileService + storage extraction, lifecycle/trust schema (additive migration), source reliability stats, expiry policy | Collector behaviour unchanged (39 tests green); lifecycle transitions unit-tested; update-during-connection scenario testable via pending-version rule | 01 contracts | `feature/profile-intelligence` |
| 03 VPN Engine | Engine adapter, state machine, auth, monitor | `app/vpn/*` behind VPNEngine protocol; engine evaluation spike report (ADR-003); licensing note | Mock-engine lifecycle tests; **real** connect/disconnect verified on a locally installed engine before any CONNECTED claim | 01 contracts, 05 policy hooks | `feature/vpn-engine` |
| 04 Desktop UI/UX | PySide6 application | `app/gui/*` pages: Dashboard, Explorer, Connection, Library, Sources, Scheduler, History, Security/Diagnostics, Settings, Logs | No dead controls; no DB/engine access from widgets; background tasks never freeze UI; AppTest-style smoke per page | 02 query service, 03 connection service, 05 dialogs policy | `feature/desktop-ui` |
| 05 Security Engineering | Threat model, trust policy, credentials, leak controls | `docs/security/*`, `app/security/*`, redaction filter, kill-switch design (deferred per ADR-008) | Dangerous-directive profiles blocked by default; secrecy tests (logs/reports/DB contain no secrets); DNS/IPv6 diagnostics tested connected+disconnected | 01 contracts; reviews 02/03/04 | `feature/security` |
| 06 QA & Reliability | Test strategy, gates, release evidence | `docs/qa/TEST_STRATEGY.md`, layer-split tests, performance + recovery scenarios, release checklist evidence | Existing 39 tests preserved in CI; new modules have unit tests; integration suite covers collect→eligible→connect(mock)→record | All (acceptance) | `feature/qa` |

## Stage order & gates

- **Stage A (01) — done by this pack.** Gate: audit + contracts written.
- **Stage B (01+05) — engine evaluation spike + trust/credential design.**
  Gate: ADR-003 decided with licence evidence; contracts §3–5 approved.
- **Stage C (01+02+06) — foundation code:** `app/core`, migrations,
  ProfileService/ServerQueryService extraction, typed settings view.
  Gate: 39 existing tests green + new lifecycle/migration tests.
- **Stage D (03+05) — VPN engine** against a locally installed engine.
  Gate: real connect → verified CONNECTED → monitored → clean disconnect,
  with logs; auth-failure and crash cases covered by tests (mocked where
  a live server is unavailable, live where possible).
- **Stage E (04) — PySide6 desktop** on the contracts. Gate: every control
  wired, background tasks off-thread, pages smoke-tested.
- **Stage F (all) — system integration:** update-during-connection,
  restart/recovery, notifications, background-while-closed verification.
- **Stage G (05+06) — hardening:** security suite, leak diagnostics
  connected/disconnected, 10k-record performance check, Win10/11 matrix.
- **Stage H (06+Chief) — release:** pinned deps, installer reproducibility,
  signing decision documented, release checklist (INTEGRATION_STATUS) all
  items evidenced, then merge `develop` → `main` + tagged release.
