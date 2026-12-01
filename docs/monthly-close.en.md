# Monthly close

The `close-month` subcommand locally closes the competence before the execution date and promotes a new monthly reference after validating the result. The process is manual: the repository does not install or schedule a Windows Task Scheduler, cron, or other operating-system job.

## Prerequisites

- A movement workbook for the competence being closed.
- The active reference workbook path, whose header must identify that same competence.
- An archive directory for an immutable copy of the previous reference.
- A report directory.
- A local JSON file for the simulated task board.

Use synthetic data only in the public project. The active reference, report, archive, and JSON file may contain company names and operational quantities. Store them appropriately and keep them out of Git.

## Eligibility and competence

The closed competence is the month immediately before the execution date. The command becomes eligible on the first Monday of the following month and remains eligible on any later date. If the scheduled run does not happen, a later manual run in the same month is still allowed.

The optional `--as-of` argument supplies an execution date for tests and controlled recovery. When omitted, the application uses the current local date.

Example: with `--as-of 2026-12-07`, the closed competence is November 2026. A run on December 6 is not yet eligible; December 7 or any later date is.

## Run the close

In PowerShell, with the virtual environment active and the package installed:

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07
```

Arguments:

| Argument | Required | Description |
|---|---|---|
| `--movement-dir` | Yes | Local folder containing movement workbooks. |
| `--reference` | Yes | Path to the Excel file representing the active reference. |
| `--archive-dir` | Yes | Folder receiving the archived copy of the previous reference. |
| `--output-dir` | Yes | Folder for the reconciliation report for the closed competence. |
| `--task-board` | Yes | Persistent JSON used to create simulated tasks without duplicates. |
| `--as-of` | No | Execution date in `YYYY-MM-DD` format; defaults to the current date. |

The report is named `reconciliation_YYYY-MM.xlsx`. The archived file name is based on the active file and the closed competence, for example `active-reference_2026-11_archived.xlsx`.

## How the next reference is built

The movement workbook is selected by the existing discovery rules: latest Release Date within the competence, with file modification time used only as a tie-breaker. The greatest actual Release Date defines the cutoff; a movement on the final calendar day is not required.

The next reference contains only companies with at least one `LIBERADO` record in the closed competence. For each company:

- The next competence's expected quantity becomes the actual released total.
- The next competence's scheduled days become the unique observed release days.
- Companies present in the previous reference but without movement are removed.
- Newly observed companies with movement are included.

## Execution order and promotion safety

1. Validate the execution date and active reference.
2. Discover and read the movement workbook for the closed competence.
3. Set the cutoff to the greatest actual release date and calculate the comparison.
4. Generate the Excel report.
5. Build the next competence's reference in a temporary workbook.
6. Read the candidate back and validate its competence, companies, quantities, and days.
7. Process `Menor` companies in the local board. The normalized company + competence key makes retries idempotent.
8. Archive a byte-for-byte copy of the previous reference.
9. Atomically replace the active reference path with the validated candidate.

The active reference is promoted only after the previous steps succeed. If task creation, candidate validation, or archiving fails, the active file remains on the previous version. The report may already exist and some tasks may already have been created; the next run skips existing tasks and can continue the close.

If the process is repeated after promotion, the previous reference is recovered from the archive. The application checks that the active reference still matches the reconstructed result before repeating promotion. If the active reference has been changed since closing, the retry stops rather than silently overwriting it.

## Limitations

The workflow is local and sequential. It does not integrate with Monday.com, create external tasks, schedule itself, coordinate concurrent executions, or provide a distributed transaction across the report, JSON, and Excel files. The archived file is not a substitute for an external backup.