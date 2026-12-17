# Security and publication

This is a reusable reference template, not production-certified software.

## Before publishing

Do not include real workbooks, company/customer/contract/employee names, board/group/column IDs, tokens, cookies, credentials, internal library names, reports, logs, backups, local state, or screenshots of corporate systems. Review workbook metadata and sheet names as well.

The `.gitignore` blocks common operational files, but it does not replace a manual review of `git status` and the diff before each commit.

## Credentials and endpoint

Prefer Windows Credential Manager via `keyring`. The `MONDAY_API_TOKEN` fallback should be injected through an appropriate secrets manager. Before attaching the token, the code validates HTTPS, host, and path and accepts only `https://api.monday.com/v2`. Never print tokens in logs, exceptions, or reports.

## External integration

Live Monday item creation is disabled by default. First use a test board owned by you, adopter-owned IDs, least-privilege permissions, and synthetic data. Verify the target group and columns before allowing writes. Creating missing Dropdown options can change board structure.

## Publication rights and adopter responsibility

The repository's existing root MIT license is retained. Each adopter must obtain authorization to access its data and confirm rights to publish code derived from internal workflows. Removing names and IDs alone does not grant publication rights. Adopters must also validate retention, backups, recovery, concurrency, privacy, and local business rules.
