"""Command-line interface for local reconciliation and monthly close runs."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from operations_reconciliation.application.monthly_close import run_monthly_close
from operations_reconciliation.application.reconciliation import run_reconciliation


def _parse_competence(value: str) -> date:
    """Parse a monthly competence in the strict YYYY-MM format."""
    if len(value) != 7 or value[4] != "-":
        raise argparse.ArgumentTypeError("Competence must use YYYY-MM.")

    try:
        return date.fromisoformat(f"{value}-01")
    except ValueError as error:
        raise argparse.ArgumentTypeError("Competence must use a valid YYYY-MM month.") from error


def _parse_date(value: str) -> date:
    """Parse a calendar date in the strict YYYY-MM-DD format."""
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Dates must use YYYY-MM-DD.") from error

    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("Dates must use YYYY-MM-DD.")
    return parsed


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="operations-reconciliation",
        description="Run local operational reconciliation and monthly close workflows.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    reconcile = subparsers.add_parser(
        "reconcile",
        help="Reconcile movement and reference workbooks for one competence.",
    )
    reconcile.add_argument(
        "--movement-dir",
        type=Path,
        required=True,
        help="Directory containing movement workbooks.",
    )
    reconcile.add_argument(
        "--reference-dir",
        type=Path,
        required=True,
        help="Directory containing the monthly reference workbook.",
    )
    reconcile.add_argument(
        "--competence",
        type=_parse_competence,
        required=True,
        metavar="YYYY-MM",
        help="Monthly competence to reconcile.",
    )
    reconcile.add_argument(
        "--cutoff-date",
        type=_parse_date,
        required=True,
        metavar="YYYY-MM-DD",
        help="Last release date included in the comparison.",
    )
    reconcile.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Destination .xlsx file for the reconciliation report.",
    )
    reconcile.add_argument(
        "--evaluation-date",
        type=_parse_date,
        metavar="YYYY-MM-DD",
        help="Date used to evaluate classifications (defaults to the cutoff date).",
    )
    reconcile.add_argument(
        "--task-board",
        type=Path,
        metavar="PATH",
        help="Optional JSON file for persistent local simulation of underpaid tasks.",
    )

    close = subparsers.add_parser(
        "close-month",
        help="Preview the previous month close; apply requires explicit confirmation.",
    )
    close.add_argument(
        "--movement-dir",
        type=Path,
        required=True,
        help="Directory containing monthly movement workbooks.",
    )
    close.add_argument(
        "--reference",
        type=Path,
        required=True,
        help="Path to the active monthly reference workbook (.xlsx).",
    )
    close.add_argument(
        "--archive-dir",
        type=Path,
        required=True,
        help="Directory where the closed reference will be archived.",
    )
    close.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Directory where the closed-month Excel report will be written.",
    )
    close.add_argument(
        "--task-board",
        type=Path,
        required=True,
        help="JSON path for persistent task simulation and retry-safe task creation.",
    )
    close.add_argument(
        "--as-of",
        type=_parse_date,
        metavar="YYYY-MM-DD",
        help="Execution date override for deterministic runs (defaults to today).",
    )
    close.add_argument(
        "--apply",
        action="store_true",
        help="Persist simulated tasks, archive the current reference, and promote the candidate.",
    )
    close.add_argument(
        "--confirm-promotion",
        type=_parse_competence,
        metavar="YYYY-MM",
        help="Required with --apply: explicitly confirm the exact competence being closed.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the selected CLI command and return a process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "reconcile":
            result = run_reconciliation(
                movement_directory=args.movement_dir,
                reference_directory=args.reference_dir,
                competence=args.competence,
                cutoff_date=args.cutoff_date,
                output_path=args.output,
                evaluation_date=args.evaluation_date,
                task_board_path=args.task_board,
            )
            print("Reconciliation completed successfully.")
            print(f"Movement workbook: {result.movement_workbook}")
            print(f"Reference workbook: {result.reference_workbook}")
            print(f"Report: {result.output_workbook}")
            if result.task_board_result is not None:
                task_result = result.task_board_result
                print("Local task-board simulation:")
                print(f"Eligible companies: {task_result.eligible_companies}")
                print(f"Created tasks: {task_result.created_tasks}")
                print(f"Skipped existing tasks: {task_result.skipped_existing}")
            return 0

        result = run_monthly_close(
            movement_directory=args.movement_dir,
            reference_path=args.reference,
            archive_directory=args.archive_dir,
            output_directory=args.output_dir,
            task_board_path=args.task_board,
            as_of_date=args.as_of,
            apply=args.apply,
            confirm_promotion=args.confirm_promotion,
        )
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    status = (
        "Monthly close applied successfully."
        if result.applied
        else "Monthly close preview completed successfully."
    )
    print(status)
    print(f"Competence closed: {result.competence:%Y-%m}")
    print(f"Cutoff date: {result.cutoff_date:%Y-%m-%d}")
    print(f"Candidate reference: {result.candidate_reference_workbook}")
    print(f"Report: {result.report_workbook}")
    print(f"Tasks planned: {result.task_board_result.eligible_companies}")
    if result.applied:
        print(f"Archived reference: {result.archived_reference_workbook}")
        print(f"Active next reference: {result.active_reference_workbook}")
        print(f"Tasks created: {result.task_board_result.created_tasks}")
        print(f"Existing tasks skipped: {result.task_board_result.skipped_existing}")
        if result.reference_was_already_promoted:
            print("Recovered an already-promoted monthly close.")
    else:
        print("No archive, task-board JSON, or active reference was changed.")
        print("Review the candidate workbook before applying with --apply --confirm-promotion YYYY-MM.")
    return 0
