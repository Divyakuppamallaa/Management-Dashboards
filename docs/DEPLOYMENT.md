# Deploy HireFlow

## Production configuration

Use an HTTPS origin for the frontend and FastAPI. Connect the API to a dedicated PostgreSQL database. Build with Node.js 24 and run the API on Python 3.14.

| Setting | Production value |
| --- | --- |
| `HIREFLOW_ENV` | `production` |
| `DATABASE_URL` | PostgreSQL connection URL from the deployment secret store. Use the database provider’s required TLS settings. |
| `PUBLIC_URL` | Required HTTPS frontend origin that users visit, with no path. The API automatically trusts this origin for CORS and browser writes. Invitations and password resets use it. |
| `CORS_ORIGINS` | Optional comma-separated list of additional trusted HTTPS frontend origins. Entries grant both credentialed CORS and permission to send browser writes. Use exact origins, including non-default ports. |
| `VITE_API_URL` | Optional public HTTPS API origin for a separate API on the same site. Requests and resume links use this origin. Supply it to Vite at build time and rebuild after a change. Leave it blank when the frontend serves or proxies `/api`. |
| `HIREFLOW_WEB_ROOT` | Absolute path to the Vite `dist` folder when FastAPI serves the frontend. Omit when a reverse proxy serves it. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | STARTTLS SMTP configuration for invitations and password reset. Port defaults to 587. |

## Build, migrate and start

For a Linux deployment such as AWS, run from the project directory with backend secrets configured and the frontend build setting supplied:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python -m alembic -c database/alembic.ini upgrade head
export HIREFLOW_WEB_ROOT="$(pwd)/frontend/dist"
.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8001
```

Set `HIREFLOW_WEB_ROOT` only when FastAPI serves the built frontend. Align the private service port with the reverse proxy or load balancer target. From Windows PowerShell, use these equivalents once the Python virtual environment exists:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Push-Location -LiteralPath frontend
npm.cmd ci
npm.cmd run build
Pop-Location
.\.venv\Scripts\python.exe -m alembic -c database\alembic.ini upgrade head
$env:HIREFLOW_WEB_ROOT = (Resolve-Path -LiteralPath frontend\dist).Path
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8001
```

Run the migration once before serving traffic. If a reverse proxy serves the frontend, rewrite SPA paths to `index.html` and proxy `/api/*`, `/health`, `/ready` and the applicable documentation paths to FastAPI. Preserve the browser’s `Origin` header and configure trusted forwarded headers for the deployment network. If the frontend and API use different sites, use the frontend proxy so the browser can keep using the `SameSite=Strict` session cookie. [Vite build-time environment variables](https://vite.dev/guide/env-and-mode), [FastAPI credentialed CORS](https://fastapi.tiangolo.com/tutorial/cors/)

### Staging checklist from a second laptop

1. Record the deployed source revision. Check `/health` and `/ready` through the proxy, and verify an anonymous `/api/auth/me` returns 401.
2. Send one invitation to a controlled inbox. On the second laptop, open the HTTPS invitation, set a password, sign in and reload the assigned dashboard. Sign out and confirm the session is gone. Both laptops should use the same shared API and database.
3. Approve a synthetic requirement, open its detail, then move it to **On Hold** and verify a permitted edit persists. Exercise an approved requirement’s separate **Create ATS job** action.
4. As a test candidate, upload and download a PDF resume, then download the submitted copy from the application. As the authorized recruiter, download that copy from ATS. Verify the preview and downloads reach the intended API origin.

Run `python -m backend prune-auth` periodically to remove expired sessions, reset tokens and attempt rows. Back up PostgreSQL and rehearse restores.

## Migration impact

- Revision `0001` creates new `hf_*` tables and `hf_schema_version`. It does not modify the columns or rows of `public.crm_companies`, `public.crm_leads` or legacy `users`. Browser records are not imported automatically.
- Revision `0002` converts HireFlow primary and foreign key identifiers to PostgreSQL `UUID`, preserving existing UUID values and relationships. It gives the internal workspace settings row a fixed UUID. Apply it in the same maintenance window as the updated API. Existing clients continue exchanging UUID strings in JSON, and SQLite stores those strings as text.
- Revision `0003` moves active HireFlow tables from `public` into the schemas below and renames them. It preserves UUIDs, row data, foreign keys, indexes, and the original constraint names. Alembic records the revision in `public.hf_schema_version`.
- Revision `0004` adds a nullable `deletedAt` timestamp to `hireflow_auth.users`. Existing accounts keep their status. User deletion revokes credentials and preserves the account row and its recruitment references.
- Revision `0005` archives deleted users’ previous email addresses and releases them for fresh invitations. Active and inactive accounts keep their sign-in addresses. A downgrade stops if a released address has since been reused.
- Revision `0006` adds `CANDIDATE` and a unique, nullable `hireflow_ats.candidates."userId"` foreign key to `hireflow_auth.users.id` with `ON DELETE SET NULL`. It follows the local `0004` and `0005` revisions and supersedes the teammate’s conflicting revision number.
- Revision `0007` adds job publication state, resume references and private document, email verification and outbound email tables. Backups now include resume files. [Candidate Portal operations](CANDIDATE_PORTAL.md)

| Previous table | Table after `0003` |
| --- | --- |
| `public.hf_users` | `hireflow_auth.users` |
| `public.hf_sessions` | `hireflow_auth.sessions` |
| `public.hf_reset_tokens` | `hireflow_auth."resetTokens"` |
| `public.hf_login_attempts` | `hireflow_auth."loginAttempts"` |
| `public.hf_companies` | `hireflow_crm.companies` |
| `public.hf_contacts` | `hireflow_crm.contacts` |
| `public.hf_leads` | `hireflow_crm.leads` |
| `public.hf_deals` | `hireflow_crm.deals` |
| `public.hf_requirements` | `hireflow_crm."hiringRequirements"` |
| `public.hf_activities` | `hireflow_crm.activities` |
| `public.hf_settings` | `hireflow_crm."workspaceSettings"` |
| `public.hf_jobs` | `hireflow_ats.jobs` |
| `public.hf_candidates` | `hireflow_ats.candidates` |
| `public.hf_applications` | `hireflow_ats.applications` |
| `public.hf_stage_events` | `hireflow_ats."applicationStageEvents"` |
| `public.hf_interviews` | `hireflow_ats.interviews` |
| `public.hf_referrals` | `hireflow_ats.referrals` |
| `public.hf_notifications` | `hireflow_ats.notifications` |

Apply `0003` with the corresponding backend release. Review reporting queries and other consumers that reference the former `public.hf_*` names before deployment. SQL clients must quote mixed-case table names, such as `hireflow_crm."hiringRequirements"`. Rehearse the upgrade and rollback on a disposable copy and take a database backup before deployment. `alembic downgrade 0002` reverses the table moves and renames. The migration will stop if it encounters a schema name collision or a PostgreSQL lock that exceeds five seconds.

### Legacy data
- For an existing installation, inventory column types, constraints and row counts on a read-only copy. Map old IDs and reviewed browser records during an isolated import rehearsal. The CRM Settings page offers an export of browser records saved on the same origin by the earlier release. Check source and destination counts, relationships and duplicates before any approved import.
- The authenticated aliases `/companies` and `/leads` use the new CRM storage. Current `/api/*` lists return paginated envelopes, and permissions and validation apply to writes. Review old HTTP clients before switching them over.
- An application rollback can keep the newly added schema. An Alembic downgrade drops the HireFlow tables and their data. Rehearse it only on a disposable database and keep a tested recovery plan.
