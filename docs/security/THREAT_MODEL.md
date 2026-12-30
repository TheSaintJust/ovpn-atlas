# Threat Model (Agent 05 — Security Engineering, Stage A draft)

Profiles are **untrusted data** from public sources. Atlas processes them
daily; the desktop must never execute them casually.

| Threat | Existing control (v1) | Gap → planned control |
|---|---|---|
| Malicious `.ovpn` (exec directives `up/plugin/script-security`, hooks) | Validator warns; files are never executed by Atlas today | **Policy BLOCK by default** for exec directives unless user trusted that exact SHA256 (CONTRACTS §3) |
| Malicious ZIP bundle | Traversal members refused, size/entry limits, HTTPS only | Keep; add decompressed-size + ratio limits in Stage C review |
| Credential exposure | No credentials exist in v1; metadata exports exclude contents | Credential Manager only (ADR-005), log-redaction filter, secrecy tests in CI |
| Compromised/mitm'd source | HTTPS, conditional requests, SHA256 recorded, source attribution | TLS verification stays on (no `verify=False` anywhere — grep gate); provenance shown in UI |
| Over-trusting free servers (privacy/legal) | Validator ≠ trust (documented) | Trust tiers, per-identity first-connect warning, no auto-connect (ADR-004) |
| DNS leak while connected/disconnected | None | NetworkMonitor diagnostics with observed-facts reporting; no "protected" claims without a passed check (ADR-008) |
| IPv6 leak | None | Same diagnostics; IPv6 state shown explicitly |
| Unexpected disconnect leaks traffic | None (no connection feature yet) | Reconnect policy + deferred kill-switch design; interim: state always visible, honest FAILED/unverified states (ADR-009) |
| Privilege escalation (engine needs admin routes) | N/A yet | Least-privilege engine boundary design in Stage C spike; GUI stays non-elevated |
| Log exposure (keys in profiles echoed) | Reports/exports are metadata-only (tested) | Central redaction filter (TD-06) before auth handling lands |
| Supply-chain (deps) | `>=` ranges | Pinned versions at release (TD-09) |

## Trust model (summary; full policy in Stage B deliverable)

- **Validity** (validator) ≠ **eligibility** (policy) ≠ **trust** (user decision).
- Default: unknown source + syntactic warnings ⇒ WARN with explicit,
  SHA256-bound confirmation. Exec directives ⇒ BLOCK.
- Trust is per exact content (SHA256): a changed file re-earns scrutiny.
- Nothing auto-connects. Ever. (Auto-connect-to-trusted would need its own ADR.)

## Non-goals (explicit)

Atlas does not claim anonymity, jurisdiction advice, or guaranteed leak
protection. It shows measured network facts and labelled uncertainty.
