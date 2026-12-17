# Changelog

## [1.1.0] - 2026-12-17

### Updated — existing Robô 2
- Replaced the previous local-only demo workflow with the updated operational load-reconciliation robot in this same repository.
- Changed reconciliation identity to normalized company + load type.
- Validated the required load-type column in movement and reference workbooks; legacy references without type are rejected rather than guessed.
- Added new-load reporting by company + load type.
- Updated monthly workbook selection to prioritize the greatest valid release date, with file modification time as a tie-breaker.
- Preserved monthly close behavior: day one, moved to day two only when day one is Sunday, and catch-up on a later run.
- Added optional Monday task creation for both Menor and Não pagou, deduplicated by company + load type + competence.
- Menor items carry the latest release date; Não pagou items leave the date blank.
- Monday creation remains disabled by default and uses operator-owned workspace configuration.
- Added API endpoint allowlisting so the Monday token is only sent to the official HTTPS endpoint.
- Replaced outdated README/docs, package metadata, ignored-file rules, and CI commands.

### Quality and security
- Added synthetic regression tests for reconciliation, workbook selection, monthly reference behavior, Monday safety, and endpoint validation.
- Public examples contain no company records, real workspace IDs, tokens, local user paths, logs, or generated workbooks.
- The repository's existing root MIT license is retained. Publication rights for code derived from internal workflows must be confirmed.

## [1.0.0] - 2026-12-04

- Initial public baseline of the repository, before the updated Robô 2 workflow was incorporated.
