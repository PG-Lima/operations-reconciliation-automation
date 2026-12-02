"""End-to-end monthly close with task creation, archive, promotion, and retry."""

from datetime import date
from pathlib import Path

from openpyxl import Workbook

from operations_reconciliation.adapters.excel_reader import read_reference_workbook
from operations_reconciliation.adapters.local_task_board import LocalTaskBoard
from operations_reconciliation.application.monthly_close import run_monthly_close


def _write_movements(path: Path) -> None:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(
        [
            "Contrato",
            "Data da Liberação",
            "Situação do Arquivo",
            "Quantidade",
            "Tipo da Carga",
        ]
    )
    worksheet.append(["ACME Ltda.", date(2026, 11, 4), "LIBERADO", 30, "Vida"])
    worksheet.append(["ACME LTDA", date(2026, 11, 10), "LIBERADO", 20, "Carga"])
    worksheet.append(["Gamma Ltda.", date(2026, 11, 7), "LIBERADO", 5, "Vida"])
    worksheet.append(["New Company", date(2026, 11, 12), "LIBERADO", 5, "Vida"])
    worksheet.append(["Beta Ltda.", date(2026, 11, 8), "PENDENTE", 100, "Vida"])
    workbook.save(path)
    workbook.close()


def _write_reference(path: Path) -> None:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Referencia_Principal"
    worksheet.append(("Reference metadata 1",))
    worksheet.append(("Reference metadata 2",))
    worksheet.append(("Reference metadata 3",))
    worksheet.append(("Reference metadata 4",))
    worksheet.append(
        (
            "Empresa (Contrato)",
            "Quantidade consolidada (nov/2026)",
            "Dias de liberação observados",
        )
    )
    worksheet.append(("ACME Ltda.", 50.0, "10"))
    worksheet.append(("Beta Ltda.", 20.0, "08"))
    worksheet.append(("Gamma Ltda.", 20.0, "08"))
    workbook.save(path)
    workbook.close()


def test_closes_month_archives_promotes_and_recovers_an_already_promoted_reference(
    tmp_path: Path,
) -> None:
    movement_directory = tmp_path / "movements"
    movement_directory.mkdir()
    movement_file = movement_directory / "Movements.xlsx"
    _write_movements(movement_file)

    reference_path = tmp_path / "references" / "active-reference.xlsx"
    reference_path.parent.mkdir()
    _write_reference(reference_path)
    original_reference = reference_path.read_bytes()
    original_movement = movement_file.read_bytes()

    archive_directory = tmp_path / "archive"
    output_directory = tmp_path / "reports"
    task_board_path = tmp_path / "local-state" / "task-board.json"

    preview = run_monthly_close(
        movement_directory,
        reference_path,
        archive_directory,
        output_directory,
        task_board_path,
        as_of_date=date(2026, 12, 7),
    )
    assert preview.applied is False
    assert preview.candidate_reference_workbook.is_file()
    assert preview.report_workbook.is_file()
    assert reference_path.read_bytes() == original_reference
    assert not archive_directory.exists()
    assert not task_board_path.exists()

    result = run_monthly_close(
        movement_directory,
        reference_path,
        archive_directory,
        output_directory,
        task_board_path,
        as_of_date=date(2026, 12, 7),
        apply=True,
        confirm_promotion=date(2026, 11, 1),
    )

    assert result.competence == date(2026, 11, 1)
    assert result.next_competence == date(2026, 12, 1)
    assert result.cutoff_date == date(2026, 11, 12)
    assert result.movement_workbook == movement_file
    assert result.source_reference_workbook == reference_path
    assert result.archived_reference_workbook.is_file()
    assert result.archived_reference_workbook.read_bytes() == original_reference
    assert result.active_reference_workbook == reference_path
    assert result.report_workbook == output_directory / "reconciliation_2026-11.xlsx"
    assert result.report_workbook.is_file()
    assert not result.reference_was_already_promoted

    assert result.task_board_result.eligible_companies == 1
    assert result.task_board_result.created_tasks == 1
    assert result.task_board_result.created_titles == ("Gamma Ltda. - 2026-11",)
    assert LocalTaskBoard(task_board_path).list_titles() == ("Gamma Ltda. - 2026-11",)

    next_reference = read_reference_workbook(reference_path)
    assert next_reference.competence == date(2026, 12, 1)
    assert [
        (company.company, company.expected_quantity, company.scheduled_days)
        for company in next_reference.companies
    ] == [
        ("ACME Ltda.", 50.0, "04, 10"),
        ("Gamma Ltda.", 5.0, "07"),
        ("New Company", 5.0, "12"),
    ]
    assert all(company.company != "Beta Ltda." for company in next_reference.companies)
    assert movement_file.read_bytes() == original_movement

    archived_bytes = result.archived_reference_workbook.read_bytes()
    repeated = run_monthly_close(
        movement_directory,
        reference_path,
        archive_directory,
        output_directory,
        task_board_path,
        as_of_date=date(2026, 12, 7),
        apply=True,
        confirm_promotion=date(2026, 11, 1),
    )

    assert repeated.reference_was_already_promoted
    assert repeated.source_reference_workbook == result.archived_reference_workbook
    assert repeated.task_board_result.created_tasks == 0
    assert repeated.task_board_result.skipped_existing == 1
    assert repeated.archived_reference_workbook.read_bytes() == archived_bytes
    assert LocalTaskBoard(task_board_path).list_titles() == ("Gamma Ltda. - 2026-11",)
    assert read_reference_workbook(reference_path).competence == date(2026, 12, 1)


def test_does_not_modify_active_reference_before_first_monday(tmp_path: Path) -> None:
    movement_directory = tmp_path / "movements"
    movement_directory.mkdir()
    _write_movements(movement_directory / "Movements.xlsx")

    reference_path = tmp_path / "active-reference.xlsx"
    _write_reference(reference_path)
    original_reference = reference_path.read_bytes()

    try:
        run_monthly_close(
            movement_directory,
            reference_path,
            tmp_path / "archive",
            tmp_path / "reports",
            tmp_path / "local-state" / "tasks.json",
            as_of_date=date(2026, 12, 6),
        )
    except ValueError as error:
        assert "available from 2026-12-07" in str(error)
    else:
        raise AssertionError("The close should not run before the first Monday.")

    assert reference_path.read_bytes() == original_reference
    assert not (tmp_path / "archive").exists()
    assert not (tmp_path / "reports").exists()
