# Monthly close

The `close-month` subcommand calculates the close for the previous competence and prepares a new monthly reference. **It runs in preview mode by default**: it writes a report and a candidate workbook without archiving the active reference, promoting the candidate, or persisting tasks to the local JSON board.

This is an educational project and must be run with synthetic data. The workflow is manual; the repository does not install or schedule Windows Task Scheduler, cron, or another operating-system job.

## Prerequisites

- A synthetic movement workbook for the competence being closed.
- The active reference workbook, whose header must identify that same competence.
- An archive directory for the previous reference (used only with `--apply`).
- A directory for reports and candidates.
- A JSON path for the simulated task board (read/written only with `--apply`).

Do not use employer or customer workbooks in the public project. Keep sample data and generated artifacts outside corporate or synchronized folders.

## Eligibility and competence

The closed competence is the month immediately before the execution date. The command becomes eligible on the first Monday of the following month or later.

The optional `--as-of` argument supplies a deterministic execution date for tests. When omitted, the application uses the current local date. For example, `--as-of 2026-12-07` closes November 2026.

## Default preview

In PowerShell, with the virtual environment active and the package installed:

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07
```

The preview creates:

- `reports/reconciliation_2026-11.xlsx`: the comparison report.
- `reports/reference_candidate_2026-12.xlsx`: the next reference candidate for inspection.

Preview mode does not write to `--task-board`, create the archive file, or replace the path supplied to `--reference`. It calculates eligible tasks in memory and reports how many would be planned.

## Explicit application

After opening and reviewing the report and candidate reference, application can be requested explicitly:

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07 --apply --confirm-promotion 2026-11
```

`--apply` is required to persist simulated tasks, archive the previous reference, and promote the candidate to the path supplied through `--reference`. `--confirm-promotion` is also required and must exactly match the competence being closed, in `YYYY-MM` format. A missing or mismatched confirmation stops execution before processing the workbooks.

Even in apply mode, use only an isolated copy of synthetic files. Never point the command at real, shared, or synchronized folders.

## How the next reference is built

The movement workbook is selected using the existing discovery rules. The greatest actual Release Date in the closed competence defines the cutoff.

The next reference contains only companies with at least one `LIBERADO` record in the closed competence. Each company's next expected quantity becomes its actual released total, and its scheduled days become the unique observed release days. Companies without movement are removed; new companies with released movement are included.

## Execution order and limits

1. Validate the date and read the active reference.
2. Discover and read movements for the closed competence.
3. Calculate the comparison and generate the report.
4. Build the candidate reference and read it back to validate competence, companies, quantities, and days.
5. In preview mode, stop here and calculate tasks in memory only.
6. With `--apply`, persist simulated tasks, archive the previous reference, and atomically replace the active path with the validated candidate.

The archive is a byte-for-byte copy, and retries verify that an existing archive matches the original reference. Promotion is atomic on the same filesystem, but this does not replace human review, file isolation, or an independent backup.

## Limitations

The workflow is local and sequential. It has no Monday.com integration, external task creation, automatic scheduling, or coordination of concurrent executions. The task board is only a JSON simulation.