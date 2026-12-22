# CIN verification — HireFlow Super Admin and Admin

## What this release implements

- The same CIN Verification page is available in both the ATS and CRM navigation
  for Admin and Super Admin. The dashboards also link to it. Other roles are
  excluded by the frontend and the API.
- The CIN verification record and the existing company-registration form are synchronized in one database transaction. Changing or clearing a CIN in either screen resets the current review while preserving audit history. GSTIN and other registration details are preserved.
- Migration 20261218_company_cin follows the existing company-registration migration. Existing CINs become Pending review. Resolve duplicate legacy CINs before the migration if it reports a conflict.
- Structural 21-character CIN validation, duplicate prevention, search,
  status filter, pagination, counts, and review history.
- A saved CIN is **Pending review**, never verified solely because it fits a
  pattern. A reviewer manually checks MCA's official master-data service and
  submits their observation. The application assigns **Manually matched** only
  if the reported registry name matches the current CRM company name (ignoring
  casing and repeated whitespace) and the reported registry status is Active.
- Name mismatch, non-active/other status, Not found, and Unable to verify are
  distinct outcomes. A missing CIN is Not provided, not a fraud finding.
- Editing or clearing a CIN resets current evidence but keeps history. A company
  name change requires a new review. Concurrent edits are rejected with 409.
  Audit history is retained while the CRM company exists; deletion of that
  company cascades to its CIN records and history.

This is an attested **manual review**, not a live automated MCA API response.
It does not prove a business is trustworthy or flag a business as fraudulent.
An authorized verification provider, its contract and credentials are required
for a future automatic integration. Never put API secrets in frontend code.

Official portal: https://www.mca.gov.in/ (MCA Services → View Company / LLP Master Data).
The page does not scrape or bypass portal authentication or CAPTCHA.

## Windows PowerShell: fresh test copy

Download and extract the source ZIP. Use the outer project folder containing
`Start-HireFlow.ps1` (do not open any historical ZIP inside it).

```powershell
cd "$HOME\Downloads\HireFlow-CIN-Verification\hireflow-monorepo-main"
py -0p
node -v
Get-ChildItem "C:\Program Files\PostgreSQL"
```

If a different checkout's virtual environment is active, run `deactivate`.
For a **new, isolated database** on PostgreSQL 18:

```powershell
Unblock-File -LiteralPath .\Start-HireFlow.ps1
.\Start-HireFlow.ps1 -Initialize -PostgresBin "C:\Program Files\PostgreSQL\18\bin" -DatabasePort 55434 -Port 5176
```

The launcher creates the local PostgreSQL database, Python virtual environment,
backend/.env, applies the Alembic migrations, builds the frontend, and starts
the server. Keep the first terminal running. Pick other free ports if needed.

Open another terminal in the **same project root** and create demo users.
Choose passwords of 12 to 256 characters when prompted; there is no default
password. Do not share passwords in chat or commit them.

```powershell
.\.venv\Scripts\python.exe -m backend create-user --name "Local Super Admin" --email "superadmin@example.com" --role SUPER_ADMIN
.\.venv\Scripts\python.exe -m backend create-user --name "Local Admin" --email "admin@example.com" --role ADMIN
```

Open http://127.0.0.1:5176 and sign in. Go to CRM → Companies, create a
test company, then choose CIN Verification from either the ATS or CRM
Administration section. Use a CIN from an authorized test dataset; synthetic
format examples are not real registrations. Open the MCA portal and record
the lookup honestly. Never fabricate a registry result outside synthetic
isolated tests.

Swagger URL: http://127.0.0.1:5176/docs

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_platform.py -k cin_verification
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm.cmd run build
npm.cmd run lint
```

For subsequent launches:

```powershell
.\Start-HireFlow.ps1 -PostgresBin "C:\Program Files\PostgreSQL\18\bin" -Port 5176
```

## Existing development database (optional)

Do not initialize a second time or delete existing data. Stop the old web
server, back up the database, configure the intended existing database in
`backend/.env`, ensure the correct PostgreSQL instance is running, and
apply migrations after reviewing the Alembic graph. The local Windows
launcher can migrate and back up an existing loopback development database.

The migration is based on the existing company registration schema. Apply it after backing up the database and verify existing CINs are pending review.
