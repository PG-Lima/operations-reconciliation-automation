# Operations

## Preparation

1. Configure `.env` with the synced library name, report folder, and active reference workbook path.
2. Ensure `Planilhas/` exists inside the source folder.
3. Confirm that the active reference matches the expected competence.
4. Run initial trials with isolated copies and synthetic data.

## Daily execution

Run `python .\src\robo_comparacao.py`. The robot discovers candidate workbooks, selects the source, consolidates by company + load type, compares against the reference, writes the report, and runs Monday integration only when explicitly enabled.

## Monthly close

The previous competence closes on day one, or day two when day one is Sunday. A later execution attempts catch-up. The workbook is selected by the greatest valid release date; movement on the calendar month's final day is not required. Preserve the active reference when there is no valid source or an essential step fails.

## Validation without external effects

Run:

```powershell
python -m py_compile .\src\robo_comparacao.py
python -m unittest discover -s .\tests -v
python -m ruff check src tests
```

Tests use synthetic data and mocks. They do not access OneDrive, SharePoint, or Monday.com. Keep `MONDAY_CREATE_ITEMS_ENABLED=false` until your own test-board integration is validated.
