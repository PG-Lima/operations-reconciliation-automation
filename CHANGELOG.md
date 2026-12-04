# Changelog

All notable changes to this project are documented in this file.

## [1.0.0] - 2026-12-04

### Added
- Complete local reconciliation workflow for validated Excel movement and reference workbooks.
- Seven-worksheet Excel comparison report and deterministic source-file discovery.
- Installable command-line interface for single reconciliations and monthly closing.
- Optional persistent local JSON task-board simulation with idempotent task creation.
- Preview-first monthly close with hash-verified artifacts, explicit application confirmation, reference archiving, and validated atomic promotion.
- Bilingual documentation covering architecture, business rules, CLI usage, learning, security boundaries, and quality assurance.

### Quality
- Unit and integration test suite with 100% statement and branch coverage target.
- Ruff lint checks in continuous integration.
- Cross-platform CI matrix for Python 3.13 and 3.14 on Ubuntu, Windows, and macOS.

### Scope and limitations
- This is an independent educational and portfolio implementation that runs locally with synthetic data.
- Remote Microsoft 365, OneDrive, SharePoint, and Monday.com integrations are not included.
- Automatic operating-system scheduling, concurrent-run coordination, and production security controls are not included.
