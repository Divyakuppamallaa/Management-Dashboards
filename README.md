# HireFlow ATS + CRM

HireFlow is a single-workspace recruitment platform with React, Vite, FastAPI and PostgreSQL. The CRM tracks companies, contacts, leads, deals, activities, hiring requirements and sales reports. The ATS manages candidates, jobs, applications, interviews, referrals, notifications, users and recruitment reporting. An approved CRM requirement can create one ATS job, and its hiring progress appears in the CRM.

The public Careers Portal lists published jobs. Verified candidates can manage profiles and resumes, submit applications and track interviews and recruitment stages. [Candidate Portal guide](docs/CANDIDATE_PORTAL.md)

## Fresh Windows setup

Install Python 3.14, Node.js 24 with npm, and PostgreSQL 18. Use PowerShell 7 for the setup below. Clone the repository or extract the GitHub ZIP into a writable folder, then open PowerShell in the folder containing `Start-HireFlow.ps1`.

If PowerShell blocks an unsigned script extracted from a ZIP, use an authorized Git clone or follow your organization’s policy for trusting the verified script. Where that policy permits, `Unblock-File -LiteralPath .\Start-HireFlow.ps1` clears the download mark on that file. [PowerShell execution policies](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies)

For a new, project-local development database, run this once. The launcher installs dependencies, creates `backend/.env`, provisions PostgreSQL, applies migrations, and builds the frontend. Pass `-PostgresBin` if the PostgreSQL binaries are outside the standard installation folder. Use the manual setup below for an existing database.

```powershell
.\Start-HireFlow.ps1 -Initialize
```

When the server is ready, open a second PowerShell in the project folder and create the first application administrator. Use an email address you control and enter a password when prompted.

```powershell
.\.venv\Scripts\python.exe -m backend create-user --name "Local Administrator" --email "admin@example.com" --role SUPER_ADMIN
```

Open the browser URL printed by the launcher. The default web port is `5174` and the project-local PostgreSQL port is `55432`. You can choose free ports with `-Port` and `-DatabasePort` when initializing. The launcher uses the selected web address for new local invitation links. After initialization, start with `.\Start-HireFlow.ps1`. Stop the foreground web server with Ctrl+C. The launcher rebuilds when it sees newer frontend inputs. Use `-Build` after changing shell-provided build settings such as `VITE_API_URL`.

## Manual Windows setup

### 1. Prepare a development database

Use an existing HireFlow development database or create a dedicated database and role. This command opens the SQL client for a typical PostgreSQL 18 installation. Adjust the binary path or port for your installation.

```powershell
& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' -h 127.0.0.1 -p 5432 -U postgres -d postgres
```

At the SQL prompt, create a development role and database. The password command prompts securely.

```sql
CREATE ROLE hireflow_app LOGIN;
\password hireflow_app
CREATE DATABASE hireflow OWNER hireflow_app;
\q
```

### 2. Install and run the API

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
if (-not (Test-Path -LiteralPath backend\.env)) {
    Copy-Item -LiteralPath backend\.env.example -Destination backend\.env
}
notepad.exe backend\.env
```

Set `DATABASE_URL` in `backend/.env` to your development database. Use the `postgresql+psycopg` driver and URL-encode reserved characters in the password. To use individual settings, remove `DATABASE_URL` and set `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD`.

```powershell
.\.venv\Scripts\python.exe -m alembic -c database\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m backend create-user --name "Local Administrator" --email "admin@example.com" --role SUPER_ADMIN
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

The provisioning command prompts for the account password. Use an address you control if you intend to configure password-reset email. The API exposes [Swagger](http://127.0.0.1:8001/docs), [liveness](http://127.0.0.1:8001/health) and [readiness](http://127.0.0.1:8001/ready).

### 3. Install and run the frontend

In a second PowerShell opened at the project directory:

```powershell
Set-Location -LiteralPath frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

Open the frontend URL and sign in with the account you created. Vite forwards `/api` to port 8001 by default. Set `API_PROXY_TARGET` in `frontend/.env.local` if Uvicorn listens elsewhere. The Vite dev server and combined launcher use the same default web port. Use one mode at a time or choose a free port with `npm.cmd run dev -- --port <port>`. Set `PUBLIC_URL` to the actual URL the browser opens, including the port. [Default Vite URL](http://localhost:5174)

## Update an existing checkout

Run `git status --short --branch` first. Preserve local changes on your branch or in a separate checkout. From a clean `main` checkout, run `git pull --ff-only origin main`. Stop your foreground server and run `.\Start-HireFlow.ps1 -Build` to rebuild and restart. Keep your database configuration and use `-Initialize` only for a new project-local database. For a ZIP update, extract into a new folder and point the new checkout at the intended PostgreSQL database. Apply migrations according to the deployment guide for a shared database. [Deployment and migration guide](docs/DEPLOYMENT.md)

## Troubleshooting startup and sign-in

| Symptom | Check |
| --- | --- |
| **403** `This origin cannot change HireFlow data` | Match `PUBLIC_URL` to the browser's scheme, host, and port. Use `CORS_ORIGINS` for additional authorized frontend origins. Restart the API and open or paste the invitation on that frontend. |
| **502** `HireFlow cannot reach the API` | Check `/health` on the backend and `/ready` for its database. In Vite mode, match `API_PROXY_TARGET` to the Uvicorn listener and restart Vite after editing `.env.local`. A production proxy needs the API listener as its upstream. |
| **503** or `/ready` unavailable | Check the configured `DATABASE_URL` or `DB_*`, PostgreSQL port and credentials, and the migration revision using `python -m alembic -c database/alembic.ini current`. A working `/health` only confirms the web process is running. |
| Listener or build error | Check for an occupied port or another HireFlow process. Verify Python, npm, and PostgreSQL are available. Choose a free port and align `PUBLIC_URL`, then rerun the matching startup command. |

## Share HireFlow with teammates

For shared synthetic testing on Render, see the [Render deployment guide](docs/RENDER.md). It uses the same HTTPS URL for the frontend and API, with one Neon PostgreSQL database for everyone. A local clone starts with its own records.

1. Serve HireFlow at one HTTPS origin that everyone can reach, such as `https://hireflow.example.com`. Serve the built frontend and `/api` from that origin. Both the administrator and each invitee should open that same URL.
2. On the shared API, set `HIREFLOW_ENV=production`, `PUBLIC_URL` to that HTTPS frontend origin, and `DATABASE_URL` to your shared PostgreSQL database. Configure SMTP, migrate the database and restart the API. `PUBLIC_URL` is trusted automatically. Add other authorized frontend origins to `CORS_ORIGINS` only when needed.
3. Leave `VITE_API_URL` empty for same-origin hosting. For a separate API on the same HTTPS site, set `VITE_API_URL` to the public API origin before building. For example, `https://app.hireflow.example.com` and `https://api.hireflow.example.com` can share the same site. When the hosts are on different sites, route `/api` through the frontend origin so the browser can use its `SameSite=Strict` session cookie.
4. Check `/ready` on the shared API. Send an invitation from **User Management**. On a teammate’s laptop, open the email link, set a password, sign in, and reload the dashboard to confirm that the new session works.

The Windows launcher defaults to loopback. Use `-ListenAddress` and `-Port` or set `UVICORN_HOST` and `UVICORN_PORT` in PowerShell if a reverse proxy needs a different API listener. Keep `PUBLIC_URL` set to the URL users open through the proxy. See the [deployment guide](docs/DEPLOYMENT.md).

## Roles and initial data

| Role | Access |
| --- | --- |
| Super Admin | CRM, ATS, requirement approvals and user administration. Can manage administrator access. |
| Admin | CRM, ATS, requirement approvals and non-administrator user access. |
| Recruiter | ATS write access and company reference names for job creation. |
| Hiring Manager | Read access to assigned jobs and their recruitment records. Can submit feedback when assigned as interviewer. |
| CRM User | CRM operations and linked-job progress. Requirement approval is reserved for administrators. |
| Candidate | Own profile, resume, applications, interviews and notifications. |

A fresh database starts without business records. Use the CLI to create the first account. With SMTP configured, administrators can invite users. Invitees can open the email link or choose **Register** on the sign-in page and paste their invitation link or code. Invitations expire after 45 minutes and can be used once. For an older loopback link issued by the same database, open **Register** on the shared site and paste the full link before it expires. If it expires, use **Forgot password?** on the shared site to request a fresh password link. Login uses a revocable HttpOnly session cookie. Production cookies require HTTPS.

User Management lets authorized administrators deactivate or delete accounts. Deactivation can be reversed. Deletion revokes access and preserves recruitment history. You can invite the same email again to create a fresh account. Existing assignments stay with the deleted account. Only a Super Admin can delete another administrator, and an administrator cannot delete their own account.

## Checks

From the project directory:

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic -c database\alembic.ini current
Push-Location -LiteralPath frontend
npm.cmd run lint
npm.cmd run build
Pop-Location
```

Pytest defaults to disposable SQLite databases. To check PostgreSQL, set `HIREFLOW_TEST_DATABASE_URL` to an isolated PostgreSQL cluster where the test role can create and drop uniquely named test databases, then run Pytest again. The suite uses synthetic records and captures email in-process.

With PostgreSQL, a frontend build, Playwright and Chromium available, run `.\.venv\Scripts\python.exe -m tests.candidate_browser_smoke` to exercise emailed invitation links, password creation, login, dashboard reload and the existing candidate workflow. Set `HIREFLOW_BROWSER_HOST` to this machine’s reachable IPv4 address to run the smoke test on a LAN listener. For a split-origin smoke test, set `HIREFLOW_BROWSER_API_PORT` to an unused port and build with `VITE_API_URL` pointing to that host and port before running the smoke test.

## Deployment and existing data

The shared API entry point is `backend.main:app`. `api.ats_backend.main:app` delegates to the same app. The active frontend is under `frontend/src/`.

- [Deployment and migration guide](docs/DEPLOYMENT.md)
