# Business rules

## Reconciliation identity

The identity is normalized company + normalized load type. A company may have multiple reference rows, one per load type. Normalization ignores case, accents, and repeated whitespace while preserving source labels in reports.

## Input and consolidation

- Accepts `.xls`, `.xlsx`, and `.xlsm`; HTML-based Excel exports saved as `.xls` are recognized.
- Only rows with status `LIBERADO` are included.
- Company/contract, load type, quantity, and release date are required on released rows.
- Summary rows and blank company names are ignored.
- Quantities, release days, dates, and record counts are consolidated by company + load type.
- The cutoff includes the first day of the competence through the cutoff date, inclusive.

## Workbook selection

Selection prioritizes the greatest valid `Data da Liberação` in the requested competence. File modification time breaks ties. Remaining ties or invalid candidates stop selection conservatively.

## Classification

Each reference row is compared only with movements for the same company + load type. Through the last scheduled day, inclusive, the status remains `Aguardando`. After the deadline: `Igual` matches expected quantity; `Maior` exceeds it; `Menor` has movement below it; `Não pagou` has no release. Combinations absent from the reference appear under `Novas cargas`.

## Monthly close

The next reference contains one row for every company/load-type combination with a release. Consolidated quantity becomes the next competence's expected quantity, and observed days become scheduled days. The old reference is archived before promotion. If an essential step fails, preserve the active reference.

## Optional Monday behavior

Create items only for `Menor` and `Não pagou`, keyed by company + load type + competence. `Menor` sends its latest release date; `Não pagou` leaves the date blank. Legacy items without a type are ambiguous and may block new creation. The integration reads and creates only in the configured group; it does not update or delete existing items.

Live creation is disabled by default. Enable it only after validating an adopter-owned demo board.
