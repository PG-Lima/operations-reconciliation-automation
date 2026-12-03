import os
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest
from openpyxl import Workbook

from operations_reconciliation.adapters import reference_writer
from operations_reconciliation.adapters.excel_reader import read_reference_workbook
from operations_reconciliation.application import monthly_close
from operations_reconciliation.domain.models import ReferenceCompany, ReferenceWorkbook


def _write_movement(path: Path) -> None:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(["Contrato", "Data da Liberação", "Situação do Arquivo", "Quantidade"])
    worksheet.append(["ACME Ltda.", date(2026, 11, 10), "LIBERADO", 5])
    worksheet.append(["Beta Ltda.", date(2026, 11, 8), "PENDENTE", 100])
    workbook.save(path)
    workbook.close()


def _write_reference(path: Path, competence: date = date(2026, 11, 1)) -> None:
    reference = ReferenceWorkbook(
        companies=(
            ReferenceCompany("ACME Ltda.", 10.0, "08"),
            ReferenceCompany("Beta Ltda.", 20.0, "08"),
        ),
        competence=competence,
    )
    reference_writer.write_reference_workbook(reference, path)


def _inputs(tmp_path: Path, *, output_directory: Path | None = None):
    movement_directory = tmp_path / "movements"
    movement_directory.mkdir(exist_ok=True)
    movement_file = movement_directory / "Movements.xlsx"
    _write_movement(movement_file)

    reference_path = tmp_path / "references" / "active-reference.xlsx"
    reference_path.parent.mkdir(exist_ok=True)
    _write_reference(reference_path)
    archive_directory = tmp_path / "archive"
    reports = tmp_path / "reports" if output_directory is None else output_directory
    task_board = tmp_path / "local-state" / "tasks.json"
    return movement_directory, movement_file, reference_path, archive_directory, reports, task_board


def _run(paths, **kwargs):
    movement_directory, _, reference_path, archive_directory, reports, task_board = paths
    as_of = kwargs.pop("as_of_date", date(2026, 12, 7))
    apply = kwargs.pop("apply", True)
    confirmation = kwargs.pop("confirm_promotion", date(2026, 11, 1))
    preview = monthly_close.run_monthly_close(
        movement_directory,
        reference_path,
        archive_directory,
        reports,
        task_board,
        as_of_date=as_of,
        **kwargs,
    )
    if not apply:
        return preview
    return monthly_close.run_monthly_close(
        movement_directory,
        reference_path,
        archive_directory,
        reports,
        task_board,
        as_of_date=as_of,
        apply=True,
        confirm_promotion=confirmation,
        **kwargs,
    )


def test_first_monday_and_previous_competence_helpers() -> None:
    assert monthly_close.first_monday(2026, 12) == date(2026, 12, 7)
    assert monthly_close.first_monday(2026, 11) == date(2026, 11, 2)
    assert monthly_close.previous_competence(date(2026, 1, 1)) == date(2025, 12, 1)
    assert monthly_close.previous_competence(date(2026, 12, 31)) == date(2026, 11, 1)


def test_rejects_missing_active_reference(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="does not exist"):
        monthly_close.run_monthly_close(
            tmp_path / "movements",
            tmp_path / "missing.xlsx",
            tmp_path / "archive",
            tmp_path / "reports",
            tmp_path / "tasks.json",
            as_of_date=date(2026, 12, 7),
        )


def test_rejects_active_reference_directory(tmp_path: Path) -> None:
    active_reference = tmp_path / "reference.xlsx"
    active_reference.mkdir()

    with pytest.raises(FileNotFoundError, match="does not exist"):
        monthly_close.run_monthly_close(
            tmp_path / "movements",
            active_reference,
            tmp_path / "archive",
            tmp_path / "reports",
            tmp_path / "tasks.json",
            as_of_date=date(2026, 12, 7),
        )


def test_rejects_unsupported_active_reference_extension(tmp_path: Path) -> None:
    active_reference = tmp_path / "reference.xls"
    active_reference.write_bytes(b"not used")

    with pytest.raises(ValueError, match=r"must use the \.xlsx"):
        monthly_close.run_monthly_close(
            tmp_path / "movements",
            active_reference,
            tmp_path / "archive",
            tmp_path / "reports",
            tmp_path / "tasks.json",
            as_of_date=date(2026, 12, 7),
        )


def test_rejects_non_json_task_board_path(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    with pytest.raises(ValueError, match=r"\.json"):
        _run((*paths[:5], tmp_path / "tasks.txt"))


def test_rejects_active_reference_for_unexpected_competence(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    _write_reference(paths[2], date(2026, 10, 1))

    with pytest.raises(ValueError, match="Active reference competence must be"):
        _run(paths)


def test_rejects_already_promoted_reference_without_archive(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    _write_reference(paths[2], date(2026, 12, 1))

    with pytest.raises(FileNotFoundError, match="archive is missing"):
        _run(paths)


def test_rejects_archive_from_the_wrong_competence(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    _, _, active, archive, _, _ = paths
    _write_reference(active, date(2026, 12, 1))
    archive.mkdir()
    archived = archive / "active-reference_2026-11_archived.xlsx"
    _write_reference(archived, date(2026, 10, 1))

    with pytest.raises(ValueError, match="Archived reference does not match"):
        _run(paths)


def test_rejects_report_path_that_would_overwrite_movement_workbook(tmp_path: Path) -> None:
    movement_directory = tmp_path / "movements"
    movement_directory.mkdir()
    movement_file = movement_directory / "reconciliation_2026-11.xlsx"
    _write_movement(movement_file)
    reference_path = tmp_path / "references" / "active-reference.xlsx"
    reference_path.parent.mkdir()
    _write_reference(reference_path)
    paths = (
        movement_directory,
        movement_file,
        reference_path,
        tmp_path / "archive",
        movement_directory,
        tmp_path / "local-state" / "tasks.json",
    )
    before = reference_path.read_bytes()

    with pytest.raises(ValueError, match="output directory must be separate"):
        _run(paths)

    assert reference_path.read_bytes() == before


def test_rejects_no_released_records_in_selected_movement_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    paths = _inputs(tmp_path)
    movement_file = paths[1]
    monkeypatch.setattr(monthly_close, "discover_movement_workbook", lambda *_: movement_file)
    monkeypatch.setattr(monthly_close, "read_movement_workbook", lambda *_: ())

    with pytest.raises(FileNotFoundError, match="No released movements"):
        _run(paths)


def test_rejects_existing_archive_with_different_contents(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    _, _, reference_path, archive_directory, _, _ = paths
    archive_directory.mkdir()
    archive_path = archive_directory / "active-reference_2026-11_archived.xlsx"
    archive_path.write_bytes(b"different archive")
    before = reference_path.read_bytes()

    with pytest.raises(FileExistsError, match="different contents"):
        _run(paths)

    assert reference_path.read_bytes() == before


def test_does_not_promote_when_task_board_is_invalid(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    _, _, reference_path, archive_directory, reports, task_board = paths
    task_board.parent.mkdir()
    task_board.write_text("{invalid", encoding="utf-8")
    before = reference_path.read_bytes()

    with pytest.raises(ValueError, match="Could not read simulated task board"):
        _run(paths)

    assert reference_path.read_bytes() == before
    assert not archive_directory.exists()
    assert (reports / "reconciliation_2026-11.xlsx").is_file()


def test_does_not_promote_when_candidate_reference_fails_validation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    paths = _inputs(tmp_path)
    reference_path = paths[2]
    before = reference_path.read_bytes()
    original_reader = monthly_close.read_reference_workbook

    def invalid_candidate(path: Path):
        if Path(path).name == "reference_candidate_2026-12.xlsx":
            return ReferenceWorkbook(
                companies=(ReferenceCompany("Wrong", 1.0, "01"),),
                competence=date(2026, 12, 1),
            )
        return original_reader(path)

    monkeypatch.setattr(monthly_close, "read_reference_workbook", invalid_candidate)

    with pytest.raises(ValueError, match="does not match"):
        _run(paths)

    assert reference_path.read_bytes() == before
    assert not paths[3].exists()


def test_recovers_when_promotion_fails_after_archive_creation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    paths = _inputs(tmp_path)
    _, _, reference_path, archive_directory, _, _ = paths
    before = reference_path.read_bytes()
    real_replace = os.replace

    def fail_active_promotion(source, destination) -> None:
        if Path(destination).resolve() == reference_path.resolve():
            raise OSError("active reference is locked")
        real_replace(source, destination)

    monkeypatch.setattr(monthly_close.os, "replace", fail_active_promotion)

    with pytest.raises(OSError, match="active reference is locked"):
        _run(paths)

    archive_path = archive_directory / "active-reference_2026-11_archived.xlsx"
    assert archive_path.read_bytes() == before
    assert reference_path.read_bytes() == before

    monkeypatch.setattr(monthly_close.os, "replace", real_replace)
    recovered = _run(paths)

    assert recovered.archived_reference_workbook == archive_path
    assert recovered.next_competence == date(2026, 12, 1)
    assert read_reference_workbook(reference_path).competence == date(2026, 12, 1)


def test_ensure_archive_cleans_temporary_file_when_copy_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"source")
    archive = tmp_path / "archive"
    monkeypatch.setattr(
        monthly_close,
        "copyfileobj",
        Mock(side_effect=OSError("copy failed")),
    )

    with pytest.raises(OSError, match="copy failed"):
        monthly_close._ensure_archive(source, archive)

    assert not archive.exists()
    assert tuple(tmp_path.glob(".archive.*.tmp")) == ()


def test_ensure_archive_rejects_existing_directory_at_archive_path(tmp_path: Path) -> None:
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"source")
    archive = tmp_path / "archive"
    archive.mkdir()

    with pytest.raises(FileExistsError, match="different contents"):
        monthly_close._ensure_archive(source, archive)


def test_same_reference_rejects_competence_or_company_mismatch() -> None:
    left = ReferenceWorkbook((ReferenceCompany("ACME", 10.0, "01"),), date(2026, 12, 1))
    wrong_competence = ReferenceWorkbook(
        (ReferenceCompany("ACME", 10.0, "01"),), date(2027, 1, 1)
    )
    wrong_quantity = ReferenceWorkbook(
        (ReferenceCompany("ACME", 11.0, "01"),), date(2026, 12, 1)
    )
    different_company = ReferenceWorkbook(
        (ReferenceCompany("Beta", 10.0, "01"),), date(2026, 12, 1)
    )

    assert not monthly_close._same_reference(left, wrong_competence)
    assert not monthly_close._same_reference(left, wrong_quantity)
    assert not monthly_close._same_reference(left, different_company)


def test_candidate_validation_rejects_invalid_reference(tmp_path: Path) -> None:
    candidate_path = tmp_path / "candidate.xlsx"
    reference_writer.write_reference_workbook(
        ReferenceWorkbook((ReferenceCompany("ACME", 10.0, "01"),), date(2026, 12, 1)),
        candidate_path,
    )
    expected = ReferenceWorkbook(
        (ReferenceCompany("ACME", 12.0, "01"),),
        date(2026, 12, 1),
    )

    with pytest.raises(ValueError, match="does not match"):
        monthly_close._validate_candidate(candidate_path, expected)


def test_refuses_to_overwrite_an_already_promoted_but_changed_reference(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    active_reference = paths[2]
    archive_directory = paths[3]
    _write_reference(active_reference, date(2026, 12, 1))
    archive_directory.mkdir()
    archive_path = archive_directory / "active-reference_2026-11_archived.xlsx"
    _write_reference(archive_path, date(2026, 11, 1))
    before = active_reference.read_bytes()

    with pytest.raises(ValueError, match="no longer matches"):
        _run(paths)

    assert active_reference.read_bytes() == before


def test_rejects_archive_path_that_resolves_to_active_reference(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    paths = _inputs(tmp_path)
    active_reference = paths[2]
    monkeypatch.setattr(monthly_close, "_archive_path", lambda *_: active_reference)

    with pytest.raises(ValueError, match="Archive path must differ"):
        _run(paths)


def test_uses_today_when_as_of_date_is_omitted(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 7)

    monkeypatch.setattr(monthly_close, "date", FixedDate)
    paths = _inputs(tmp_path)

    result = monthly_close.run_monthly_close(
        paths[0],
        paths[2],
        paths[3],
        paths[4],
        paths[5],
    )

    assert result.competence == date(2026, 11, 1)


def test_same_reference_detects_length_quantity_and_schedule_mismatches() -> None:
    left = ReferenceWorkbook(
        (ReferenceCompany("ACME", 10.0, "01"),),
        date(2026, 12, 1),
    )
    empty = ReferenceWorkbook((), date(2026, 12, 1))
    no_quantity = ReferenceWorkbook(
        (ReferenceCompany("ACME", None, "01"),),
        date(2026, 12, 1),
    )
    wrong_schedule = ReferenceWorkbook(
        (ReferenceCompany("ACME", 10.0, "02"),),
        date(2026, 12, 1),
    )

    assert not monthly_close._same_reference(left, empty)
    assert not monthly_close._same_reference(no_quantity, left)
    assert not monthly_close._same_reference(left, wrong_schedule)


def test_ensure_archive_cleans_temporary_file_when_replace_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"source")
    archive = tmp_path / "archive.xlsx"
    replace = Mock(side_effect=OSError("archive rename failed"))
    monkeypatch.setattr(monthly_close.os, "replace", replace)

    with pytest.raises(OSError, match="archive rename failed"):
        monthly_close._ensure_archive(source, archive)

    replace.assert_called_once()
    assert not archive.exists()
    assert tuple(tmp_path.glob(".archive.xlsx.*.tmp")) == ()


def test_ensure_archive_cleans_up_when_temporary_file_creation_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"source")
    destination = tmp_path / "archive.xlsx"
    create_temporary = Mock(side_effect=OSError("temporary archive unavailable"))
    monkeypatch.setattr(monthly_close.tempfile, "NamedTemporaryFile", create_temporary)

    with pytest.raises(OSError, match="temporary archive unavailable"):
        monthly_close._ensure_archive(source, destination)

    create_temporary.assert_called_once()
    assert not destination.exists()
    assert tuple(tmp_path.iterdir()) == (source,)


def test_same_reference_detects_company_count_and_missing_actual_quantity() -> None:
    one_company = ReferenceWorkbook(
        (ReferenceCompany("ACME", 10.0, "01"),),
        date(2026, 12, 1),
    )
    two_companies = ReferenceWorkbook(
        (
            ReferenceCompany("ACME", 10.0, "01"),
            ReferenceCompany("Beta", 20.0, "02"),
        ),
        date(2026, 12, 1),
    )
    actual_missing_quantity = ReferenceWorkbook(
        (ReferenceCompany("ACME", None, "01"),),
        date(2026, 12, 1),
    )

    assert not monthly_close._same_reference(one_company, two_companies)
    assert not monthly_close._same_reference(one_company, actual_missing_quantity)



def test_preview_is_default_and_does_not_change_reference_archive_or_task_board(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    _, _, reference_path, archive_directory, reports, task_board = paths
    original_reference = reference_path.read_bytes()

    result = monthly_close.run_monthly_close(
        paths[0],
        reference_path,
        archive_directory,
        reports,
        task_board,
        as_of_date=date(2026, 12, 7),
    )

    assert result.applied is False
    assert result.candidate_reference_workbook.is_file()
    assert result.report_workbook.is_file()
    assert reference_path.read_bytes() == original_reference
    assert not archive_directory.exists()
    assert not task_board.exists()
    assert result.task_board_result.created_tasks == result.task_board_result.eligible_companies


def test_apply_requires_exact_competence_confirmation(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    with pytest.raises(ValueError, match="requires confirmation for competence 2026-11"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7), apply=True,
        )


def test_preview_rejects_promotion_confirmation_without_apply(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    with pytest.raises(ValueError, match="only be used together with apply"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7), confirm_promotion=date(2026, 11, 1),
        )


def test_apply_updates_reference_only_after_archive_and_candidate_validation(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    before = paths[2].read_bytes()

    result = _run(paths)

    assert result.applied is True
    assert result.candidate_reference_workbook.is_file()
    assert result.archived_reference_workbook.read_bytes() == before
    assert read_reference_workbook(paths[2]).competence == date(2026, 12, 1)
    assert paths[5].is_file()



def test_apply_rejects_changed_movement_input_after_preview(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    movement_file = paths[1]
    monthly_close.run_monthly_close(
        paths[0], paths[2], paths[3], paths[4], paths[5],
        as_of_date=date(2026, 12, 7),
    )
    movement_file.write_bytes(movement_file.read_bytes() + b"changed")

    with pytest.raises(ValueError, match="preview is stale"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7), apply=True,
            confirm_promotion=date(2026, 11, 1),
        )

    assert read_reference_workbook(paths[2]).competence == date(2026, 11, 1)
    assert not paths[3].exists()


def test_apply_rejects_changed_preview_candidate(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    result = monthly_close.run_monthly_close(
        paths[0], paths[2], paths[3], paths[4], paths[5],
        as_of_date=date(2026, 12, 7),
    )
    result.candidate_reference_workbook.write_bytes(b"tampered")

    with pytest.raises(ValueError, match="preview is stale"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7), apply=True,
            confirm_promotion=date(2026, 11, 1),
        )

    assert read_reference_workbook(paths[2]).competence == date(2026, 11, 1)
    assert not paths[3].exists()



def test_apply_requires_a_preview_manifest(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)

    with pytest.raises(ValueError, match="No monthly-close preview manifest"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7), apply=True,
            confirm_promotion=date(2026, 11, 1),
        )

    assert read_reference_workbook(paths[2]).competence == date(2026, 11, 1)
    assert not paths[3].exists()


def test_apply_rejects_an_unreadable_preview_manifest(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    manifest = monthly_close._preview_manifest_path(paths[4], date(2026, 11, 1))
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text("{invalid", encoding="utf-8")

    with pytest.raises(ValueError, match="Could not read monthly-close preview manifest"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7), apply=True,
            confirm_promotion=date(2026, 11, 1),
        )


def test_apply_rejects_a_changed_reviewed_report(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    preview = monthly_close.run_monthly_close(
        paths[0], paths[2], paths[3], paths[4], paths[5],
        as_of_date=date(2026, 12, 7),
    )
    preview.report_workbook.write_bytes(b"changed report")

    with pytest.raises(ValueError, match="preview is stale"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7), apply=True,
            confirm_promotion=date(2026, 11, 1),
        )

    assert read_reference_workbook(paths[2]).competence == date(2026, 11, 1)
    assert not paths[3].exists()


def test_preview_rejects_output_files_without_manifest(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    paths[4].mkdir()
    (paths[4] / "reconciliation_2026-11.xlsx").write_bytes(b"old report")

    with pytest.raises(ValueError, match="without a valid preview manifest"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7),
        )


def test_preview_manifest_writer_cleans_temporary_file_when_replace_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = tmp_path / "preview.json"
    monkeypatch.setattr(
        monthly_close.os,
        "replace",
        Mock(side_effect=OSError("manifest replace failed")),
    )

    with pytest.raises(OSError, match="manifest replace failed"):
        monthly_close._write_preview_manifest(manifest, {"schema_version": 1})

    assert not manifest.exists()
    assert tuple(tmp_path.glob(".preview.json.*.tmp")) == ()


def test_preview_manifest_writer_handles_temporary_file_creation_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = tmp_path / "preview.json"
    temporary = Mock(side_effect=OSError("manifest temporary unavailable"))
    monkeypatch.setattr(monthly_close.tempfile, "NamedTemporaryFile", temporary)

    with pytest.raises(OSError, match="manifest temporary unavailable"):
        monthly_close._write_preview_manifest(manifest, {"schema_version": 1})

    temporary.assert_called_once()
    assert not manifest.exists()
    assert tuple(tmp_path.iterdir()) == ()


def test_preview_task_board_deduplicates_in_memory() -> None:
    board = monthly_close._PreviewTaskBoard()
    competence = date(2026, 11, 1)

    assert board.create_task("ACME - 2026-11", company_key="acme", competence=competence)
    assert not board.create_task("ACME - 2026-11", company_key="acme", competence=competence)



def test_sha256_reads_file_and_returns_standard_digest(tmp_path: Path) -> None:
    import hashlib

    source = tmp_path / "large-input.bin"
    payload = b"operations-reconciliation" * 100_000
    source.write_bytes(payload)

    assert monthly_close._sha256(source) == hashlib.sha256(payload).hexdigest()



def test_repeated_preview_reuses_the_same_unchanged_artifacts(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    first = monthly_close.run_monthly_close(
        paths[0], paths[2], paths[3], paths[4], paths[5],
        as_of_date=date(2026, 12, 7),
    )
    report_before = first.report_workbook.read_bytes()
    candidate_before = first.candidate_reference_workbook.read_bytes()
    manifest = monthly_close._preview_manifest_path(paths[4], date(2026, 11, 1))
    manifest_before = manifest.read_bytes()

    second = monthly_close.run_monthly_close(
        paths[0], paths[2], paths[3], paths[4], paths[5],
        as_of_date=date(2026, 12, 7),
    )

    assert second.applied is False
    assert second.report_workbook.read_bytes() == report_before
    assert second.candidate_reference_workbook.read_bytes() == candidate_before
    assert manifest.read_bytes() == manifest_before
    assert not paths[3].exists()
    assert not paths[5].exists()


def test_rejects_output_directory_that_contains_reference_parent(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    before = paths[2].read_bytes()

    with pytest.raises(ValueError, match="output directory must be separate"):
        monthly_close.run_monthly_close(
            paths[0],
            paths[2],
            paths[3],
            tmp_path,
            paths[5],
            as_of_date=date(2026, 12, 7),
        )

    assert paths[2].read_bytes() == before
    assert not paths[3].exists()


def test_rejects_manifest_path_that_would_overwrite_active_reference(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    paths = _inputs(tmp_path)
    monkeypatch.setattr(
        monthly_close,
        "_preview_manifest_path",
        lambda *_: paths[2],
    )
    before = paths[2].read_bytes()

    with pytest.raises(ValueError, match="must not overwrite"):
        monthly_close.run_monthly_close(
            paths[0], paths[2], paths[3], paths[4], paths[5],
            as_of_date=date(2026, 12, 7),
        )

    assert paths[2].read_bytes() == before
    assert not paths[3].exists()



def test_rejects_archive_directory_nested_inside_movement_directory(tmp_path: Path) -> None:
    paths = _inputs(tmp_path)
    archive_directory = paths[0] / "archive"
    original_reference = paths[2].read_bytes()

    with pytest.raises(ValueError, match="movement and archive directories must be separate"):
        monthly_close.run_monthly_close(
            paths[0],
            paths[2],
            archive_directory,
            paths[4],
            paths[5],
            as_of_date=date(2026, 12, 7),
        )

    assert paths[2].read_bytes() == original_reference
    assert not archive_directory.exists()


def test_promote_candidate_handles_temporary_file_creation_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    candidate = tmp_path / "candidate.xlsx"
    active_reference = tmp_path / "references" / "active.xlsx"
    candidate.write_bytes(b"validated candidate")

    monkeypatch.setattr(
        monthly_close.tempfile,
        "NamedTemporaryFile",
        Mock(side_effect=OSError("promotion temporary unavailable")),
    )

    with pytest.raises(OSError, match="promotion temporary unavailable"):
        monthly_close._promote_candidate(candidate, active_reference)

    assert not active_reference.exists()
    assert tuple(active_reference.parent.iterdir()) == ()
