"""Write a validated monthly reference workbook."""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from operations_reconciliation.domain.models import ReferenceWorkbook
from operations_reconciliation.services.normalization import (
    normalize_company,
    parse_scheduled_days,
)

_MONTH_NAMES = (
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
)


def _validate_reference(reference: ReferenceWorkbook) -> tuple[tuple[str, float, str], ...]:
    competence = reference.competence
    if competence is None or competence.day != 1:
        raise ValueError("Reference competence must be the first day of a valid month.")
    if not reference.companies:
        raise ValueError("Reference workbook must contain at least one company.")

    selected: list[tuple[str, float, str]] = []
    seen: set[str] = set()
    for company in reference.companies:
        name = company.company.strip()
        key = normalize_company(name)
        if not key:
            raise ValueError("Reference contains a company name that cannot be normalized.")
        if key in seen:
            raise ValueError(f"Reference contains duplicate company after normalization: {name}.")
        seen.add(key)

        quantity = company.expected_quantity
        if (
            quantity is None
            or isinstance(quantity, bool)
            or not math.isfinite(quantity)
            or quantity < 0
        ):
            raise ValueError(f"Reference company {name} has an invalid expected quantity.")

        days = parse_scheduled_days(company.scheduled_days)
        if not days:
            raise ValueError(f"Reference company {name} has no valid scheduled release days.")

        selected.append((name, float(quantity), ", ".join(f"{day:02d}" for day in days)))

    return tuple(sorted(selected, key=lambda item: normalize_company(item[0])))


def write_reference_workbook(reference: ReferenceWorkbook, output_path: Path) -> Path:
    """Write a five-row-header workbook accepted by read_reference_workbook()."""
    destination = Path(output_path)
    if destination.suffix.casefold() != ".xlsx":
        raise ValueError("Reference output path must use the .xlsx extension.")

    rows = _validate_reference(reference)
    competence = reference.competence
    assert competence is not None
    quantity_header = (
        f"Quantidade consolidada "
        f"({_MONTH_NAMES[competence.month - 1]}/{competence.year})"
    )

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Referencia_Principal"
    worksheet.append(("Referência mensal",))
    worksheet.append(("Competência", competence.strftime("%m/%Y")))
    worksheet.append(("Origem", "Fechamento mensal local"))
    worksheet.append((None,))
    worksheet.append(
        (
            "Empresa (Contrato)",
            quantity_header,
            "Dias de liberação observados",
        )
    )

    for name, quantity, days in rows:
        worksheet.append((name, quantity, days))

    header_fill = PatternFill(fill_type="solid", fgColor="243B53")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[5]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    worksheet.freeze_panes = "A6"
    worksheet.auto_filter.ref = worksheet.dimensions
    worksheet.column_dimensions["A"].width = 38
    worksheet.column_dimensions["B"].width = 30
    worksheet.column_dimensions["C"].width = 34
    for cell in worksheet["B"][5:]:
        cell.number_format = '#,##0.00'

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=destination.parent,
            prefix=f".{destination.stem}.",
            suffix=".tmp.xlsx",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)

        workbook.save(temporary_path)
        os.replace(temporary_path, destination)
    except OSError:
        raise
    finally:
        workbook.close()
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return destination
