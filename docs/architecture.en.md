# Architecture and configuration

## Components

- `src/robo_comparacao.py`: entry point, business rules, and workflow orchestration.
- `tests/`: automated tests with synthetic data and mocked Monday requests.
- `.env`: adopter-specific settings; ignored by Git.
- `dados/`, `logs/`, `controle/`, and `relatorios/`: local operational state; ignored by Git.

## Sources and destinations

The robot discovers known OneDrive roots and locates the library configured through `SHARED_FOLDER_NAME`. Its `Planilhas/` child folder contains movement exports. Reports are saved under `REPORT_FOLDER_NAME/<year>/` in the same synced library. The active reference workbook is configured through `REFERENCE_WORKBOOK_PATH`; relative paths resolve from the project root.

## Main workflow

The workbook for a competence is selected by the greatest valid `Data da Liberação` among `LIBERADO` records; file modification time breaks ties. Records are consolidated by company + load type, compared with the reference, classified, and written to Excel.

The monthly close runs on day one; if it is Sunday, it moves to Monday, day two. A later execution attempts catch-up. The previous reference is archived before the new one is promoted.

## Optional Monday integration

Board, group, and column IDs belong to the adopter's own workspace and are supplied through environment variables. The token is preferably retrieved from Windows Credential Manager. Live creation is disabled by default. Before attaching the token, the code validates HTTPS, host, and path and only accepts `https://api.monday.com/v2`.

## Boundaries

The project uses locally synced folders; it does not implement Microsoft 365 API authentication. Sequential execution, OS scheduling, backups, permissions, and coordination between machines are external responsibilities.
