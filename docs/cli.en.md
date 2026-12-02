# Command-line interface

The command-line interface runs a local reconciliation without requiring a Python script to call the application function directly.

## Installation

With the virtual environment active, install the project and its dependencies:

```powershell
python -m pip install -e ".[dev]"
```

The package registers the `operations-reconciliation` command in the active Python environment.

## Run a reconciliation

```powershell
operations-reconciliation reconcile --movement-dir "data/movements" --reference-dir "data/references" --competence 2026-11 --cutoff-date 2026-11-12 --output "output/reconciliation.xlsx" --evaluation-date 2026-11-13 --task-board "local-state/task-board.json"
```

### Arguments

| Argument | Required | Description |
|---|---|---|
| `reconcile` | Yes | Subcommand that runs one reconciliation. |
| `--movement-dir` | Yes | Local folder containing movement workbooks. |
| `--reference-dir` | Yes | Local folder containing the reference workbook. |
| `--competence` | Yes | Competence in `YYYY-MM` format. |
| `--cutoff-date` | Yes | Last included release date, in `YYYY-MM-DD` format. |
| `--output` | Yes | Local report destination with the `.xlsx` extension. |
| `--evaluation-date` | No | Date used to evaluate classifications. Defaults to the cutoff date. |
| `--task-board` | No | Path to a `.json` file for persistent local simulation. If omitted, no tasks are simulated. |

The CLI validates competence and date formats before calling `run_reconciliation()`. Business rules, file discovery, workbook reading, comparison, and report generation remain in the existing application and adapters. When `--task-board` is supplied, only `Menor` companies create simulated tasks with the title `Company - YYYY-MM`; repeated runs skip identities already stored. The `local-state/` directory is ignored by Git by default.

Input directories and workbooks must exist and satisfy the [Excel contracts](learning-guide.en.md#understand-the-workbook-contracts). Discovery scans files directly inside the supplied folders and does not recurse into subdirectories.

## Run the monthly close

The command closes the competence before the execution date and can run only on the first Monday of the following month or later. When `--as-of` is omitted, the application uses the current local date. **Preview mode is the default and does not change the active reference, archive, or task-board JSON.**

```powershell
operations-reconciliation close-month --movement-dir "data/movements" --reference "data/reference/active-reference.xlsx" --archive-dir "data/reference-archive" --output-dir "reports" --task-board "local-state/task-board.json" --as-of 2026-12-07
```

| Argument | Required | Description |
|---|---|---|
| `--movement-dir` | Yes | Local folder containing movement workbooks. |
| `--reference` | Yes | Active reference Excel workbook for the competence being closed. |
| `--archive-dir` | Yes | Folder for the archived previous reference; used only with `--apply`. |
| `--output-dir` | Yes | Folder for the report and candidate reference. |
| `--task-board` | Yes | JSON path for the simulated board; written only with `--apply`. |
| `--as-of` | No | Execution date in `YYYY-MM-DD` format; defaults to the current date. |
| `--apply` | No | Requests effective application: persist tasks, archive the previous reference, and promote the candidate. |
| `--confirm-promotion` | With `--apply` | Confirms the exact competence in `YYYY-MM`; must accompany `--apply`. |

Preview creates `reconciliation_YYYY-MM.xlsx` and `reference_candidate_YYYY-MM.xlsx` under `--output-dir`. To apply, review both files and rerun with `--apply --confirm-promotion YYYY-MM`. The existing candidate is read back and validated; if it no longer matches the current data, application stops rather than silently replacing it. Use synthetic data only in isolated directories.

When applied, the workflow persists simulated tasks, archives a byte-for-byte copy of the previous reference, and promotes the validated candidate. The command remains manual; the repository does not configure Windows Task Scheduler or another operating-system scheduler.

Execution is manual. The repository does not configure Windows Task Scheduler or another operating-system scheduler. See the [monthly close guide](monthly-close.en.md) for prerequisites, full execution order, and recovery limitations.

## Exit codes

- `0`: command completed. Monthly-close output identifies whether a preview or an application completed.
- `1`: execution failure, including a missing/invalid source, a close date that is not yet eligible, a stale candidate, invalid task-board JSON, or archive/promotion failure. A preview may already have generated a report or candidate before a later failure.
- `2`: missing or invalid arguments handled by argparse.

The CLI does not create sample data, schedule runs, access remote services, or create tasks on external boards. In the default monthly-close preview, the active reference, archive, and task-board JSON are not changed. Only explicit use of `--apply` can modify the supplied output paths, after the exact competence is confirmed. Never run this command against employer production data or directories.

## Verification

Run the interface tests:

```powershell
python -m pytest tests/unit/test_cli.py -v
```

Also run the complete quality suite before proposing changes.
