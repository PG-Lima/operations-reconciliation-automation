# Architecture — Operations Reconciliation Automation

This project is an independent, layered Python application for reconciling operational movements against a reference schedule. The original script is used only as a behavioral reference. Employer-specific paths, corporate workbooks, credentials, board identifiers, and external service configurations are not part of this public implementation.

## Overview

The local execution is coordinated by `application/reconciliation.py` through the `run_reconciliation()` function. It receives the movement and reference directories, the competence, the cutoff date, and the output report path. The evaluation date is optional.

The current workflow follows these steps:

1. Validate the relationship between the competence, cutoff date, and evaluation date.
2. Discover the matching movement and reference workbooks.
3. Read and validate the selected files.
4. Consolidate released movements.
5. Compare the results with the reference and apply domain classifications.
6. Generate the Excel report at the supplied destination.
7. Return a `ReconciliationResult` containing the selected file paths, comparison result, and report path.

## Application layers

- **Domain (`domain/`):** immutable typed models representing reconciliation data and results.
- **Services (`services/`):** normalization, movement consolidation, comparison rules, and selection of `Menor` companies for simulated tasks. These rules do not depend on Excel files or external services.
- **Adapters (`adapters/`):** Excel workbook reading and validation, local file discovery, Excel report generation, and persistence for the simulated task board.
- **Application (`application/`):** coordinates single reconciliations and monthly closing with controlled reference archiving and promotion.
- **CLI (`cli.py`):** parses terminal arguments, validates date formats, and calls the application function without duplicating business rules.

## Excel input adapter

The `adapters/excel_reader.py` module converts source files into typed domain models.

The movement reader accepts `.xls`, `.xlsx`, and `.xlsm` files. It also recognizes HTML-based Excel exports by inspecting their content, including files saved with the `.xls` extension.

The reference reader expects the `Referencia_Principal` worksheet and uses row 5 as the default header row. Headers are identified by normalized names or by the prefixes defined in the data contract.

The domain layer does not depend on Pandas and does not need to know workbook filenames, worksheet names, or spreadsheet presentation details.

## Excel report output adapter

The `adapters/excel_report.py` module serializes an already-computed `ComparisonReport` into an `.xlsx` file at the local path supplied by the caller.

The report contains seven worksheets: `Resumo`, `Aguardando`, `Menor`, `Igual`, `Maior`, `Não pagou`, and `Novas empresas`.

The adapter creates the destination directory when needed. It does not recalculate classifications, modify input workbooks, or access external services.

## Excel file discovery

The `adapters/file_discovery.py` module scans only the supplied local directory and does not recurse into subdirectories.

Hidden files, Excel temporary files, empty files, and unsupported extensions are ignored. A non-empty candidate workbook that fails validation stops discovery and reports the filename.

For movement workbooks, only released records whose release date belongs to the requested competence are considered. Selection prioritizes the latest release date; file modification time is used only as a tie-breaker. If the criteria are still tied, discovery fails as ambiguous.

For the reference workbook, the competence extracted from the header must match the requested competence, and exactly one matching file must exist.

Discovery receives explicitly supplied local paths and dates. It does not search OneDrive, SharePoint, or other remote services, and it does not move, rename, or modify files.

## Single-run orchestration

The `run_reconciliation()` function coordinates the workflow described in this document. When omitted, the evaluation date defaults to the cutoff date.

The application rejects:
- A cutoff date whose competence does not match the requested competence.
- An evaluation date earlier than the cutoff date.
- An output path that would overwrite either selected input workbook.

On completion, the function returns a `ReconciliationResult` containing the selected workbooks, the comparison report, and the output file path.

## Command-line interface

The `operations-reconciliation` entry point provides the `reconcile` and `close-month` subcommands. The first calls `run_reconciliation()` for an explicitly supplied competence. The second calls `run_monthly_close()` to close the month before the execution date, using explicit paths for the active reference, archive directory, report directory, and local task-board JSON.

The CLI validates date formats and delegates processing to application functions. It does not implement business rules or workbook reading and writing. The process exit code is `0` on success, `1` for execution failures, and `2` for invalid arguments handled by argparse. The CLI does not install an operating-system scheduler; the command must be run on or after the eligible date.

## Local task-board simulation

The `adapters/local_task_board.py` adapter persists the simulated board in a local JSON file. Each visible task contains only its title; internal identity metadata stores the normalized company and competence to support deduplication across repeated runs.

The `services/task_creation.py` service selects only rows classified as `Menor` and builds the title `Company - YYYY-MM`. The application runs this step only when `task_board_path` is supplied. The file is validated before updates, and writes use a temporary file followed by atomic replacement. The simulator is intended for sequential local runs; it does not coordinate concurrent writers.

The Excel report is written before task-board simulation. Therefore, a failure while reading or updating the JSON file can end the run with an error even though the report has already been produced.

## Monthly close with preview and explicit application

The `application/monthly_close.py` function coordinates closing the competence immediately before the execution date. The command becomes eligible on the first Monday of the following month or later.

**Preview is the default behavior.** It calculates the reconciliation and writes the following files to the output directory:

- `reconciliation_YYYY-MM.xlsx`: report for the closed competence.
- `reference_candidate_YYYY-MM.xlsx`: proposed reference for the next competence.
- `monthly_close_preview_YYYY-MM.json`: manifest containing the competence, execution date, and SHA-256 hashes for the source reference, movement workbook, report, and candidate.

Preview calculates eligible tasks in memory. It does not read or write the persistent task-board JSON, create the archive, or replace the active reference.

To apply a reviewed preview, the CLI requires both `--apply` and `--confirm-promotion YYYY-MM`, with the exact competence being closed. Application must reuse the same `--as-of` date, input workbooks, and paths used for preview. The hashes and competence/execution date recorded in the manifest are checked; changes to reviewed artifacts or inputs block application. To generate a new preview after changing inputs, report, or candidate, use a clean output directory.

The movement, active-reference, archive, task-board, and output directories must be separate and must not be nested within one another. This prevents reports, manifests, or archived copies from overwriting inputs or persistent state.

During explicit application, the workflow first validates the persistent task-board state, archives a byte-for-byte copy of the previous reference, persists simulated tasks, and finally promotes the validated candidate through atomic replacement. If promotion fails after tasks have been written, a retry can reuse the archive and skip existing tasks. The active reference changes only at the promotion step.

The workflow remains local and sequential. It does not coordinate concurrent closes or provide a distributed transaction across the JSON board, report, archive, and active reference. A failure can leave preview artifacts or tasks persisted before promotion; idempotent retries support recovery but do not replace backups or human review.

## Current implementation boundaries

Execution is local and depends on paths supplied by the caller. The project does not authenticate with remote services, directly access Microsoft 365 or Monday.com environments, or create tasks on external boards. The local simulation does not replace a real integration.

The application does not install or automatically run a scheduler. An operator must run `close-month` on the first Monday of the month or later.

Source workbooks are read by the reconciliation workflow and should not be modified. The report is generated at a separate output path, and the application prevents that path from overwriting the selected input files.

## Remaining planned work

Automatic operating-system scheduling and any real remote-service integration remain outside the scope of this milestone. Monthly closing is available as a manual local command.

## Monthly-close guarantees and limitations

The application validates the candidate reference before promotion, keeps an archived copy of the previous version, and uses atomic replacement to update the active path. A retry can recover an already completed promotion or continue after an earlier failure without duplicating tasks.

These guarantees apply to the sequential local workflow. There is no coordination between concurrent executions, no distributed transaction across the report, JSON board, and Excel file, and no backup outside the configured archive directory.