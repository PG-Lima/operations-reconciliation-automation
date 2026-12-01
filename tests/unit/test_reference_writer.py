from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest

from operations_reconciliation.adapters import reference_writer
from operations_reconciliation.adapters.excel_reader import read_reference_workbook
from operations_reconciliation.domain.models import ReferenceCompany, ReferenceWorkbook


def _reference(
    companies: tuple[ReferenceCompany, ...] = (
        ReferenceCompany("Ácme Ltda.", 25.5, "04, 08"),
        ReferenceCompany("Beta Ltda.", 0.0, "12"),
    ),
    competence: date | None = date(2026, 12, 1),
) -> ReferenceWorkbook:
    return ReferenceWorkbook(companies=companies, competence=competence)


def test_writes_reference_that_can_be_read_back(tmp_path: Path) -> None:
    destination = tmp_path / "references" / "reference.xlsx"

    result = reference_writer.write_reference_workbook(_reference(), destination)
    parsed = read_reference_workbook(result)

    assert result == destination
    assert result.is_file()
    assert parsed.competence == date(2026, 12, 1)
    assert parsed.companies == _reference().companies


@pytest.mark.parametrize(
    ("reference", "message"),
    [
        (_reference(competence=None), "competence"),
        (_reference(competence=date(2026, 12, 2)), "competence"),
        (_reference(companies=()), "at least one company"),
        (_reference(companies=(ReferenceCompany("!!!", 1.0, "02"),)), "cannot be normalized"),
        (_reference(companies=(ReferenceCompany("ACME", None, "02"),)), "invalid expected quantity"),
        (_reference(companies=(ReferenceCompany("ACME", True, "02"),)), "invalid expected quantity"),
        (_reference(companies=(ReferenceCompany("ACME", float("nan"), "02"),)), "invalid expected quantity"),
        (_reference(companies=(ReferenceCompany("ACME", -1.0, "02"),)), "invalid expected quantity"),
        (_reference(companies=(ReferenceCompany("ACME", 1.0, ""),)), "no valid scheduled"),
        (_reference(companies=(ReferenceCompany("ACME", 1.0, "32"),)), "no valid scheduled"),
        (
            _reference(
                companies=(
                    ReferenceCompany("ACME Ltda.", 1.0, "02"),
                    ReferenceCompany("Ácme Ltda.", 2.0, "03"),
                )
            ),
            "duplicate company",
        ),
    ],
)
def test_rejects_invalid_reference_data(
    tmp_path: Path,
    reference: ReferenceWorkbook,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        reference_writer.write_reference_workbook(reference, tmp_path / "reference.xlsx")


def test_rejects_non_xlsx_output(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"\.xlsx"):
        reference_writer.write_reference_workbook(_reference(), tmp_path / "reference.xls")


def test_cleans_candidate_when_atomic_replace_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    destination = tmp_path / "reference.xlsx"
    replace = Mock(side_effect=OSError("promotion failed"))
    monkeypatch.setattr(reference_writer.os, "replace", replace)

    with pytest.raises(OSError, match="promotion failed"):
        reference_writer.write_reference_workbook(_reference(), destination)

    replace.assert_called_once()
    assert not destination.exists()
    assert tuple(tmp_path.iterdir()) == ()


def test_cleans_up_when_writer_cannot_create_temporary_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    create_temporary_directory = Mock(side_effect=OSError("temporary directory unavailable"))
    monkeypatch.setattr(
        reference_writer.tempfile,
        "TemporaryDirectory",
        create_temporary_directory,
    )

    with pytest.raises(OSError, match="temporary directory unavailable"):
        reference_writer.write_reference_workbook(_reference(), tmp_path / "reference.xlsx")

    create_temporary_directory.assert_called_once()
    assert tuple(tmp_path.iterdir()) == ()
