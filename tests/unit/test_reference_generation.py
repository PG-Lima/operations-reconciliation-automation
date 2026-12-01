from datetime import date

import pytest

from operations_reconciliation.domain.models import (
    Classification,
    CompanyComparison,
    CompanyMovement,
    ComparisonReport,
)
from operations_reconciliation.services.reference_generation import build_next_reference


def _comparison(
    company: str,
    quantity: float,
    days: tuple[int, ...],
    records: int,
) -> CompanyComparison:
    return CompanyComparison(
        company=company,
        expected_quantity=100.0,
        quantity_released=quantity,
        quantity_missing=max(100.0 - quantity, 0),
        quantity_excess=max(quantity - 100.0, 0),
        scheduled_days=(8,),
        last_scheduled_day=date(2026, 11, 8),
        released_days=days,
        first_release=date(2026, 11, days[0]) if days else None,
        last_release=date(2026, 11, days[-1]) if days else None,
        released_records=records,
        load_types=("Carga",) if records else (),
        classification=Classification.BELOW if records else Classification.UNPAID,
        observation="Synthetic test",
    )


def _movement(company: str, quantity: float, days: tuple[int, ...], records: int) -> CompanyMovement:
    return CompanyMovement(
        company_key=company.upper(),
        company=company,
        quantity_released=quantity,
        released_days=days,
        first_release=date(2026, 11, days[0]),
        last_release=date(2026, 11, days[-1]),
        released_records=records,
        load_types=("Vida",),
    )


def _report(
    rows: tuple[CompanyComparison, ...],
    unreferenced: tuple[CompanyMovement, ...] = (),
) -> ComparisonReport:
    return ComparisonReport(
        rows=rows,
        unreferenced_companies=unreferenced,
        reference_companies=len(rows),
        companies_with_movement=sum(row.released_records > 0 for row in rows),
        companies_without_movement=sum(row.released_records == 0 for row in rows),
        total_quantity_released=sum(row.quantity_released for row in rows)
        + sum(item.quantity_released for item in unreferenced),
        total_referenced_quantity_released=sum(row.quantity_released for row in rows),
        total_unreferenced_quantity_released=sum(item.quantity_released for item in unreferenced),
    )


def test_builds_reference_from_released_companies_and_new_companies() -> None:
    report = _report(
        (
            _comparison("Beta Ltda.", 0.0, (), 0),
            _comparison("Ácme Ltda.", 25.5, (4, 8), 2),
        ),
        (_movement("New Company", 5.0, (12,), 1),),
    )

    result = build_next_reference(report, date(2026, 12, 1))

    assert result.competence == date(2026, 12, 1)
    assert [(item.company, item.expected_quantity, item.scheduled_days) for item in result.companies] == [
        ("Ácme Ltda.", 25.5, "04, 08"),
        ("New Company", 5.0, "12"),
    ]


def test_requires_first_day_of_next_competence() -> None:
    with pytest.raises(ValueError, match="first day"):
        build_next_reference(_report((_comparison("ACME", 10.0, (4,), 1),)), date(2026, 12, 2))


def test_rejects_no_companies_with_released_records() -> None:
    report = _report((_comparison("ACME", 0.0, (), 0),))

    with pytest.raises(ValueError, match="without released companies"):
        build_next_reference(report, date(2026, 12, 1))


@pytest.mark.parametrize(
    ("company", "quantity", "days", "message"),
    [
        ("!!!", 10.0, (4,), "cannot be normalized"),
        ("ACME", float("nan"), (4,), "finite and non-negative"),
        ("ACME", -1.0, (4,), "finite and non-negative"),
        ("ACME", 10.0, (), "valid observed release days"),
        ("ACME", 10.0, (0,), "valid observed release days"),
        ("ACME", 10.0, (32,), "valid observed release days"),
    ],
)
def test_rejects_invalid_released_company_data(
    company: str,
    quantity: float,
    days: tuple[int, ...],
    message: str,
) -> None:
    report = _report((_comparison(company, quantity, days, 1),))

    with pytest.raises(ValueError, match=message):
        build_next_reference(report, date(2026, 12, 1))


def test_rejects_duplicate_companies_after_normalization() -> None:
    report = _report(
        (_comparison("ACME Ltda.", 10.0, (4,), 1),),
        (_movement("Ácme Ltda.", 5.0, (8,), 1),),
    )

    with pytest.raises(ValueError, match="duplicate company"):
        build_next_reference(report, date(2026, 12, 1))


def test_reference_company_rejects_zero_release_records() -> None:
    from operations_reconciliation.services.reference_generation import _reference_company

    with pytest.raises(ValueError, match="at least one released record"):
        _reference_company("ACME", 0.0, (), 0)
