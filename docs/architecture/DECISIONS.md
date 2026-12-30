# Architecture Decision Records

Chief Engineer owned. Reversing a decision requires a superseding ADR.

## ADR-001 — Preserve the collection engine (Accepted)
The v1 collector/adapters/SQLite/scheduler remain the discovery system of
record. The desktop programme adds services around them; it does not fork
a second downloader. Storage extraction (TD-02) is a refactor with the
existing tests as the behaviour spec, not a rewrite.

## ADR-002 — PySide6 desktop alongside Streamlit (Accepted)
New desktop UI is PySide6 (`app/gui`). The Streamlit dashboard stays
operational during transition and is deprecated only when the desktop
passes the Stage F exit criteria (all pages wired, no dead controls).
PySide6 is an **optional desktop dependency** (`requirements-desktop.txt`)
so headless collection/CI stays light and unaffected.

## ADR-003 — VPN engine selection requires an evaluation spike (Accepted, decision pending)
Candidates: OpenVPN Community engine vs OpenVPN 3 core/CLI.
Stage C must evaluate, with evidence: Windows service/privilege model,
management interface, licensing for redistribution (preliminary expectation
to verify: Community GPLv2, OpenVPN 3 core MPLv2 — **do not bundle either
engine in an installer until licence terms are reviewed**), DCO/Wintun
driver implications, and unattended operation.
Until then: development integrates against a **locally installed** engine
only, behind the `VPNEngine` protocol (CONTRACTS §5), so the choice cannot
break the UI or profile layers.

## ADR-004 — No automatic connections (Accepted)
Newly discovered profiles are never auto-connected. Eligibility requires
Policy ALLOW (or a recorded one-time WARN confirmation). An optional
"trusted servers" auto-connect policy may be designed later, is off by
default, and requires its own ADR + Security sign-off.

## ADR-005 — Credentials in Windows Credential Manager only (Accepted)
Opt-in storage via the `CredentialStore` contract; otherwise prompt per
connection. No plaintext secrets in SQLite/settings/logs. Log redaction
filter is a release gate (TD-06).

## ADR-006 — Additive, backed-up SQLite migrations (Accepted)
`user_version` migrations, backup-before-migrate, additive-first changes.
The connection-outcome + lifecycle/trust columns needed by the desktop are
added this way in Stage C/D. Downgrade path = restore the pre-migration backup.

## ADR-007 — Background work reuses Task Scheduler + collector lock (Accepted)
No Windows *service* in the desktop v2 line. Headless jobs keep running
via the existing scheduled tasks; the desktop's in-app jobs go through the
same `CollectionEngine` and lock, so GUI-open and GUI-closed collection can
never overlap or diverge.

## ADR-008 — Kill switch deferred and off by default (Accepted)
Fail-closed firewall control is experimental until its ruleset is proven on
Windows 10/11 with an emergency-restore path and DNS/IPv6 tests. Until then
the product offers leak *diagnostics* (observed facts), never claims of
guaranteed protection. Enabling it later requires Security + QA sign-off.

## ADR-009 — Verification defines CONNECTED (Accepted)
Engine process start ≠ connected. CONNECTED requires tunnel-up plus the
configured verification (assigned IP / external-IP change). Unverifiable
tunnels surface as FAILED(unverified) or an explicit unverified state —
never as a green "Connected".
