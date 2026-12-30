# VPN Engine Evaluation Spike (Stage B, Agent 03)

Date: 2026-12-30 · Decision owner: Chief Engineer · Implements ADR-003.

## Evidence (official sources fetched during the spike)

- OpenVPN Community (OpenVPN/openvpn `COPYING`): *"OpenVPN is distributed
  under the GPL license version 2"* with an OpenSSL linking exception;
  "OpenVPN" is a trademark of OpenVPN Inc.
- OpenVPN 3 core (OpenVPN/openvpn3 `LICENSE.md`): *dual-licensed AGPLv3-only
  OR MPLv2*, with an OpenSSL linking permission for the AGPL option.
  The repo describes a C++ class library plus a minimal `cli` wrapper,
  used as the core of the OpenVPN Connect clients; Windows builds need
  Visual Studio 2022 + CMake + vcpkg.
- This machine (measured): neither engine is installed; PySide6 6.12.1
  installed offscreen-smoke-tested during this stage.

## Comparison against Atlas requirements

| Criterion | OpenVPN Community (2.x) | OpenVPN 3 core + cli | OpenVPN Connect (product) |
|---|---|---|---|
| Windows presence | Official Windows installer, `openvpn.exe` + Interactive Service (`openvpnserv`) + TAP/Wintun | Library; Windows needs a from-source build (VS2022/vcpkg) | Official closed-source client494 |
| Automation API for a third-party manager | **Management interface** (TCP/local socket, state/log/auth/bytecount events) — documented, scriptable | C++ API + minimal CLI wrapper; no stable mgmt-interface equivalent for embedders | No supported headless profile-management API for third parties is assumed |
| Privilege model | Direct `openvpn.exe` needs elevation for routes/tap; the Interactive Service exists precisely so non-elevated GUIs can connect via the service | Connect uses a privileged DCO service daemon (client app stays unprivileged) | Same service model (proprietary) |
| Licence (redistribution) | GPLv2 (+OpenSSL exception): bundling imposes source-offer + notice duties for the engine component; trademark limits on branding | MPLv2 option is library-friendly for linking; AGPL option is not — the MPLv2 path needs file-level source availability | Proprietary — not redistributable by Atlas |
| Fit for Stage D | **Best available now**: separate-process invocation (no linking), mgmt interface matches CONTRACTS §5 event model | Deferred adapter behind the same protocol; revisit after a Windows `ovpncli` build spike | Not a dependency |

## Decision (ADR-003, conditional)

1. **Stage D implements the Community adapter first**, against a locally
   installed official OpenVPN Community for Windows, driven through its
   management interface by `app/vpn/process_manager`. Atlas never links
   engine code and never bundles the engine in v2.0 installers.
2. **Privilege boundary is a Stage D design task with Security sign-off:**
   preferred path is the Interactive Service (non-elevated UI); a small
   elevated helper with a strict allow-listed command set is the fallback;
   "run the whole GUI elevated" is rejected.
3. **OpenVPN 3 adapter is deferred** behind the same `VPNEngine` protocol;
   its MPLv2 option is the only considered bundling path, after a build
   spike and a licence review (notices, source availability, trademark).
4. Until an engine is installed locally, **no connection feature may claim
   verified status** (ADR-009). The Stage D exit gate requires a real
   connect → verified → disconnect cycle, preferably against a profile
   from the user's own/trusted server rather than a free public relay.

## Open spike items carried into Stage D

- Interactive Service API ergonomics from Python (named-pipe protocol used
  by openvpn-gui) vs the elevated-helper fallback — prototype both, pick
  with Security review.
- Whether the Community installer's Wintun is used by default on current
  Windows builds and how assigned-IP/route verification reads back.
- Auth-prompt flow over the management interface with Credential Manager
  (CONTRACTS §4) and log-redaction verification.
