# Changelog

All notable changes to OVPN Atlas are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-12-30

### Added
- Professional branding: OVPN Atlas icon (`assets/`), exe icon and Windows
  file version metadata, Streamlit theme and dashboard logo.
- Double-click `OvpnAtlas.exe` launcher (also available as `OvpnManager.exe`).
- MIT LICENSE, GitHub Actions CI (Windows, Python 3.12/3.13), badges.
- `.gitattributes` / `.editorconfig` for consistent cross-machine checkouts.

### Changed
- Streamlit `use_container_width` replaced with the current `width="stretch"` API.

## [1.0.0] - 2026-12-30

### Added
- Incremental collection engine with per-source manifests, conditional
  requests (ETag/Last-Modified), exponential-backoff retries, robots.txt support.
- Five source adapters: VPNGate, local directories, GitHub repositories,
  direct `.ovpn`/ZIP bundles, provider downloads (public/no-login only).
- Validation engine (syntax, inline blocks, references, exec-directive warnings),
  SHA256 de-duplication with source attribution, change/missing tracking.
- SQLite database (`database/ovpn.db`) with configs, sightings, identity state,
  collection runs and exports; immutable archive + Country/Provider library.
- Scheduling: in-app timer (6-hourly incremental, daily cleanup/report,
  weekly reconciliation) plus Windows Task Scheduler jobs.
- Streamlit dashboard (8 pages): overview, library, source manager,
  scheduler, validation, duplicates, history, settings.
- Exports: folder, ZIP, individual files, metadata CSV/JSON (no secrets).
- `INSTALL.ps1` / `START.ps1`, headless job wrappers, pytest suite (39 tests).
