"""Coordinate a safe, repeatable monthly close and reference promotion."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import date, timedelta
from math import isclose
from pathlib import Path
from shutil import copyfileobj

from operations_reconciliation.adapters.excel_reader import (
    read_movement_workbook,
    read_reference_workbook,
)
from operations_reconciliation.adapters.excel_report import write_comparison_report
from operations_reconciliation.adapters.file_discovery import discover_movement_workbook
from operations_reconciliation.adapters.local_task_board import LocalTaskBoard
from operations_reconciliation.adapters.reference_writer import write_reference_workbook
from operations_reconciliation.domain.models import ComparisonReport, ReferenceWorkbook
from operations_reconciliation.services.comparison import compare_companies
from operations_reconciliation.services.consolidation import consolidate_releases
from operations_reconciliation.services.reference_generation import build_next_reference
from operations_reconciliation.services.task_creation import (
    TaskBoardSimulationResult,
    create_underpaid_tasks,
)


@dataclass(frozen=True, slots=True)
class MonthlyCloseResult:
    """Files and business results produced by one monthly close."""

    competence: date
    next_competence: date
    cutoff_date: date
    movement_workbook: Path
    source_reference_workbook: Path
    archived_reference_workbook: Path
    active_reference_workbook: Path
    report_workbook: Path
    comparison: ComparisonReport
    next_reference: ReferenceWorkbook
    task_board_result: TaskBoardSimulationResult
    reference_was_already_promoted: bool
    candidate_reference_workbook: Path
    applied: bool


class _PreviewTaskBoard:
    """Collect planned tasks in memory without reading or writing persistent state."""

    def __init__(self) -> None:
        self._identities: set[tuple[str, str]] = set()

    def create_task(
        self,
        title: str,
        *,
        company_key: str,
        competence: date,
    ) -> bool:
        identity = (company_key, competence.strftime("%Y-%m"))
        if identity in self._identities:
            return False
        self._identities.add(identity)
        return True


def first_monday(year: int, month: int) -> date:
    """Return the first Monday of a calendar month."""
    first_day = date(year, month, 1)
    return first_day + timedelta(days=(-first_day.weekday()) % 7)


def previous_competence(value: date) -> date:
    """Return the first day of the month immediately before value's month."""
    first_of_month = date(value.year, value.month, 1)
    previous_month_day = first_of_month - timedelta(days=1)
    return date(previous_month_day.year, previous_month_day.month, 1)


def _archive_path(reference_path: Path, competence: date, archive_directory: Path) -> Path:
    return archive_directory / (
        f"{reference_path.stem}_{competence:%Y-%m}_archived{reference_path.suffix}"
    )


def _same_reference(left: ReferenceWorkbook, right: ReferenceWorkbook) -> bool:
    if left.competence != right.competence or len(left.companies) != len(right.companies):
        return False

    left_companies = {item.company: item for item in left.companies}
    right_companies = {item.company: item for item in right.companies}
    if left_companies.keys() != right_companies.keys():
        return False

    for name, expected in left_companies.items():
        actual = right_companies[name]
        if expected.expected_quantity is None or actual.expected_quantity is None:
            return False
        if not isclose(expected.expected_quantity, actual.expected_quantity, abs_tol=1e-9):
            return False
        if expected.scheduled_days != actual.scheduled_days:
            return False
    return True


def _ensure_archive(source: Path, destination: Path) -> Path:
    """Create an immutable archive copy, allowing an identical retry."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if not destination.is_file() or destination.read_bytes() != source.read_bytes():
            raise FileExistsError(
                f"Archive already exists with different contents: {destination}"
            )
        return destination

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            with source.open("rb") as source_stream:
                copyfileobj(source_stream, temporary)
            temporary.flush()
            os.fsync(temporary.fileno())

        os.replace(temporary_path, destination)
    except OSError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise

    return destination


def _validate_candidate(
    candidate_path: Path,
    expected: ReferenceWorkbook,
) -> ReferenceWorkbook:
    candidate = read_reference_workbook(candidate_path)
    if not _same_reference(candidate, expected):
        raise ValueError("Generated next reference does not match the validated closing result.")
    return candidate


def _sha256(path: Path) -> str:
    """Return the SHA-256 digest of a file without loading it all into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _preview_manifest_path(output_directory: Path, competence: date) -> Path:
    return output_directory / f"monthly_close_preview_{competence:%Y-%m}.json"


def _write_preview_manifest(path: Path, payload: dict[str, object]) -> None:
    """Persist preview provenance atomically beside its reviewed artifacts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(payload, temporary, ensure_ascii=False, indent=2, sort_keys=True)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
    except OSError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def _validate_preview_manifest(
    manifest_path: Path,
    *,
    competence: date,
    execution_date: date,
    source_reference: Path,
    movement_workbook: Path,
    report_workbook: Path,
    candidate_workbook: Path,
) -> None:
    """Require the exact unchanged preview generated from the current input files."""
    if not manifest_path.is_file():
        raise ValueError(
            "No monthly-close preview manifest was found. Run the preview first, review "
            "its report and candidate workbook, then apply with the same inputs and date."
        )
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read monthly-close preview manifest: {error}") from error

    expected = {
        "schema_version": 1,
        "competence": competence.strftime("%Y-%m"),
        "execution_date": execution_date.isoformat(),
        "source_reference_sha256": _sha256(source_reference),
        "movement_workbook_sha256": _sha256(movement_workbook),
        "report_sha256": _sha256(report_workbook),
        "candidate_reference_sha256": _sha256(candidate_workbook),
    }
    if not isinstance(payload, dict) or payload != expected:
        raise ValueError(
            "The monthly-close preview is stale or one of its reviewed files has changed. "
            "Create a fresh preview in a clean output directory before applying."
        )


def _promote_candidate(candidate_path: Path, active_reference: Path) -> None:
    """Atomically copy a validated candidate over the active reference."""
    active_reference.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=active_reference.parent,
            prefix=f".{active_reference.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            with candidate_path.open("rb") as source_stream:
                copyfileobj(source_stream, temporary)
            temporary.flush()
            os.fsync(temporary.fileno())

        os.replace(temporary_path, active_reference)
    except OSError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def run_monthly_close(
    movement_directory: Path,
    reference_path: Path,
    archive_directory: Path,
    output_directory: Path,
    task_board_path: Path,
    *,
    as_of_date: date | None = None,
    apply: bool = False,
    confirm_promotion: date | None = None,
) -> MonthlyCloseResult:
    """Preview the previous month's close, or apply it after explicit confirmation.

    A normal run writes only a report and candidate reference under the output directory.
    It never changes the active reference, archive, or persistent task-board JSON. Applying
    the close requires both apply=True and confirmation of the exact competence.
    """
    execution_date = date.today() if as_of_date is None else as_of_date
    competence = previous_competence(execution_date)
    next_competence = date(execution_date.year, execution_date.month, 1)
    if apply and confirm_promotion != competence:
        raise ValueError(
            f"Applying the close requires confirmation for competence {competence:%Y-%m}."
        )
    if not apply and confirm_promotion is not None:
        raise ValueError("Promotion confirmation can only be used together with apply=True.")

    eligible_date = first_monday(execution_date.year, execution_date.month)
    if execution_date < eligible_date:
        raise ValueError(
            f"Monthly close for {competence:%Y-%m} is available from {eligible_date:%Y-%m-%d}."
        )

    movement_root = Path(movement_directory)
    active_reference = Path(reference_path)
    archive_root = Path(archive_directory)
    output_root = Path(output_directory)
    task_board = Path(task_board_path)

    if not active_reference.exists() or not active_reference.is_file():
        raise FileNotFoundError(f"Active reference workbook does not exist: {active_reference}")
    if active_reference.suffix.casefold() != ".xlsx":
        raise ValueError("Active reference workbook must use the .xlsx extension.")
    if task_board.suffix.casefold() != ".json":
        raise ValueError("Task-board storage path must use the .json extension.")

    output_resolved = output_root.resolve()
    named_directories = (
        ("movement", movement_root.resolve()),
        ("reference", active_reference.parent.resolve()),
        ("archive", archive_root.resolve()),
        ("task-board", task_board.parent.resolve()),
    )
    for index, (left_name, left_path) in enumerate(named_directories):
        for right_name, right_path in named_directories[index + 1 :]:
            if (
                left_path == right_path
                or left_path.is_relative_to(right_path)
                or right_path.is_relative_to(left_path)
            ):
                raise ValueError(
                    f"Monthly-close {left_name} and {right_name} directories must be separate."
                )

    for directory_name, directory in named_directories:
        if (
            output_resolved == directory
            or output_resolved.is_relative_to(directory)
            or directory.is_relative_to(output_resolved)
        ):
            raise ValueError(
                f"Monthly-close output directory must be separate from {directory_name} directories."
            )

    archived_reference = _archive_path(active_reference, competence, archive_root)
    if archived_reference.resolve() == active_reference.resolve():
        raise ValueError("Archive path must differ from the active reference path.")

    active_reference_data = read_reference_workbook(active_reference)
    already_promoted = active_reference_data.competence == next_competence

    if active_reference_data.competence == competence:
        source_reference_path = active_reference
    elif already_promoted:
        if not archived_reference.is_file():
            raise FileNotFoundError(
                "Active reference is already promoted, but its monthly archive is missing."
            )
        source_reference_path = archived_reference
    else:
        raise ValueError(
            f"Active reference competence must be {competence:%Y-%m} "
            f"or {next_competence:%Y-%m}; found {active_reference_data.competence!r}."
        )

    source_reference = read_reference_workbook(source_reference_path)
    if source_reference.competence != competence:
        raise ValueError("Archived reference does not match the competence being closed.")

    movement_workbook = discover_movement_workbook(movement_root, competence)
    movement_records = read_movement_workbook(movement_workbook)
    month_records = tuple(
        record
        for record in movement_records
        if record.release_date.year == competence.year
        and record.release_date.month == competence.month
    )
    if not month_records:
        raise FileNotFoundError(f"No released movements were found for {competence:%Y-%m}.")

    cutoff_date = max(record.release_date for record in month_records)
    movements = consolidate_releases(month_records, cutoff_date)
    comparison = compare_companies(
        source_reference.companies,
        movements,
        cutoff_date,
        execution_date,
    )

    report_path = output_root / f"reconciliation_{competence:%Y-%m}.xlsx"
    candidate_output_path = output_root / f"reference_candidate_{next_competence:%Y-%m}.xlsx"
    manifest_path = _preview_manifest_path(output_root, competence)
    protected_paths = {
        movement_workbook.resolve(),
        source_reference_path.resolve(),
        active_reference.resolve(),
        archived_reference.resolve(),
        task_board.resolve(),
    }
    generated_paths = {
        report_path.resolve(),
        candidate_output_path.resolve(),
        manifest_path.resolve(),
    }
    if generated_paths.intersection(protected_paths):
        raise ValueError(
            "Monthly report, candidate, and manifest paths must not overwrite an input, reference, archive, or task board."
        )

    next_reference = build_next_reference(comparison, next_competence)
    if apply:
        _validate_preview_manifest(
            manifest_path,
            competence=competence,
            execution_date=execution_date,
            source_reference=source_reference_path,
            movement_workbook=movement_workbook,
            report_workbook=report_path,
            candidate_workbook=candidate_output_path,
        )
        validated_candidate = _validate_candidate(candidate_output_path, next_reference)
        report_workbook = report_path
    else:
        if manifest_path.exists():
            _validate_preview_manifest(
                manifest_path,
                competence=competence,
                execution_date=execution_date,
                source_reference=source_reference_path,
                movement_workbook=movement_workbook,
                report_workbook=report_path,
                candidate_workbook=candidate_output_path,
            )
            validated_candidate = _validate_candidate(candidate_output_path, next_reference)
            report_workbook = report_path
        else:
            if report_path.exists() or candidate_output_path.exists():
                raise ValueError(
                    "Monthly-close output files exist without a valid preview manifest. "
                    "Use a clean output directory to create a new preview."
                )
            report_workbook = write_comparison_report(comparison, report_path)
            write_reference_workbook(next_reference, candidate_output_path)
            validated_candidate = _validate_candidate(candidate_output_path, next_reference)
            _write_preview_manifest(
                manifest_path,
                {
                    "schema_version": 1,
                    "competence": competence.strftime("%Y-%m"),
                    "execution_date": execution_date.isoformat(),
                    "source_reference_sha256": _sha256(source_reference_path),
                    "movement_workbook_sha256": _sha256(movement_workbook),
                    "report_sha256": _sha256(report_workbook),
                    "candidate_reference_sha256": _sha256(candidate_output_path),
                },
            )

    if already_promoted and not _same_reference(active_reference_data, validated_candidate):
        raise ValueError(
            "Active reference no longer matches the previously promoted monthly close."
        )

    if apply:
        board = LocalTaskBoard(task_board)
        # Validate persistent task-board state before creating an archive or new tasks.
        board.list_titles()
        _ensure_archive(source_reference_path, archived_reference)
        task_result = create_underpaid_tasks(comparison, competence, board)
        _promote_candidate(candidate_output_path, active_reference)
    else:
        task_result = create_underpaid_tasks(comparison, competence, _PreviewTaskBoard())

    return MonthlyCloseResult(
        competence=competence,
        next_competence=next_competence,
        cutoff_date=cutoff_date,
        movement_workbook=movement_workbook,
        source_reference_workbook=source_reference_path,
        archived_reference_workbook=archived_reference,
        active_reference_workbook=active_reference,
        report_workbook=report_workbook,
        comparison=comparison,
        next_reference=validated_candidate,
        task_board_result=task_result,
        reference_was_already_promoted=already_promoted,
        candidate_reference_workbook=candidate_output_path,
        applied=apply,
    )
