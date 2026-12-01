"""Build the next monthly reference from actual released movements."""

from __future__ import annotations

import math
from datetime import date

from operations_reconciliation.domain.models import (
    CompanyComparison,
    CompanyMovement,
    ComparisonReport,
    ReferenceCompany,
    ReferenceWorkbook,
)
from operations_reconciliation.services.normalization import normalize_company


def _reference_company(
    company: str,
    quantity_released: float,
    released_days: tuple[int, ...],
    released_records: int,
) -> ReferenceCompany:
    if released_records < 1:
        raise ValueError("Only companies with at least one released record enter the next reference.")
    if not normalize_company(company):
        raise ValueError("A released company cannot be normalized for the next reference.")
    if not math.isfinite(quantity_released) or quantity_released < 0:
        raise ValueError("Released quantity must be finite and non-negative.")
    if not released_days or any(day < 1 or day > 31 for day in released_days):
        raise ValueError("A released company must contain valid observed release days.")

    days = tuple(sorted(set(released_days)))
    return ReferenceCompany(
        company=company.strip(),
        expected_quantity=quantity_released,
        scheduled_days=", ".join(f"{day:02d}" for day in days),
    )


def build_next_reference(
    report: ComparisonReport,
    competence: date,
) -> ReferenceWorkbook:
    """Build the next month's reference using companies released in the closed month.

    The next month's expected quantity is the closed month's released total. Its
    observed release days become the scheduled-day reference for the next competence.
    Companies with no released records are excluded, while unreferenced companies with
    released records are included.
    """
    if competence.day != 1:
        raise ValueError("Next reference competence must be the first day of its month.")

    companies: list[ReferenceCompany] = []
    indexed: dict[str, ReferenceCompany] = {}

    sources: tuple[CompanyComparison | CompanyMovement, ...] = (
        *report.rows,
        *report.unreferenced_companies,
    )
    for source in sources:
        if source.released_records == 0:
            continue
        company = _reference_company(
            company=source.company,
            quantity_released=source.quantity_released,
            released_days=source.released_days,
            released_records=source.released_records,
        )
        key = normalize_company(company.company)
        if key in indexed:
            raise ValueError(
                f"Next reference contains duplicate company after normalization: {company.company}."
            )
        indexed[key] = company
        companies.append(company)

    if not companies:
        raise ValueError("Cannot create the next reference without released companies.")

    companies.sort(key=lambda item: normalize_company(item.company))
    return ReferenceWorkbook(companies=tuple(companies), competence=competence)
