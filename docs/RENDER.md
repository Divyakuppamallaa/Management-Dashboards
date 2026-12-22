# HireFlow on Render with Neon

Use this setup for a temporary team test with synthetic data. The team opens one HTTPS address. The Python web service serves the Vite build and `/api`, including direct links and page refreshes. The API uses the same origin for cookies, write validation and invitation links. PostgreSQL holds the shared ATS, CRM and candidate records, including private resume files.

## Create a Free Neon database

1. In the [Neon Console](https://console.neon.tech/), create a project named `hireflow-test` on the **Free** plan. Choose **PostgreSQL 18** and **AWS Asia Pacific (Singapore)**. Use the default database and start with an empty project for synthetic test records. [Neon regions](https://neon.com/docs/introduction/regions)
2. Click **Connect** and turn **Connection pooling** off. Copy the **direct** connection URL to Render in the next section. The direct connection supports Alembic migrations and keeps the app's existing SQLAlchemy pool as the only app-side pool. [Neon connection options](https://neon.com/docs/connect/connect-from-any-app)
3. Change `sslmode=require` in the connection URL to `sslmode=verify-full`. Keep `channel_binding=require` or add it if it is absent. The Render Blueprint uses the operating system's CA roots for certificate and hostname verification. Paste the URL only into the Render secret field or the masked terminal prompt below. [Neon TLS setup](https://neon.com/docs/connect/connect-securely)

## Deploy the Blueprint

1. In the [Render Dashboard](https://dashboard.render.com/), select the intended workspace. Check **Billing** for included hours, build minutes and bandwidth. This Blueprint provisions a web service only and uses the database in Neon.
2. Choose **New → Blueprint** and connect `vigneshwarreddy-kasarla/hireflow-monorepo` with your GitHub account. If the repository is missing, grant the Render GitHub App access to this repository through GitHub or ask a repository owner to grant it.
3. Name the Blueprint `hireflow-test`. Choose `deployment/render-hireflow` and set **Blueprint Path** to `render.yaml`. Confirm the plan creates only the **Free** `hireflow-web` service in Singapore. Paste the direct Neon URL into the `DATABASE_URL` secret prompt, then select **Deploy Blueprint**.
4. In the web service's **Logs**, check that the Vite build succeeded and Alembic reached the current revision before Uvicorn started. The startup command runs `alembic upgrade head`, which initializes the empty HireFlow database or applies pending migrations. Review upcoming migrations before deploying a later revision.
5. Copy the live service URL displayed by Render. Open it in a browser, then open `/health` and `/ready` on the same host. Expect HTTP 200 with `{"status":"ok"}` and `{"status":"ready","database":"connected"}` respectively. A `/ready` 503 means the database connection or migration revision needs attention. Use **Manual Deploy** for subsequent application deploys. Render can sync Blueprint configuration changes separately.

### Environment

| Setting | Value |
| --- | --- |
| `DATABASE_URL` | Direct Neon URL with `sslmode=verify-full&channel_binding=require`, entered as a Render secret. |
| `PGSSLMODE`, `PGSSLROOTCERT`, `PGCHANNELBINDING` | Blueprint sets `verify-full`, `system` and `require`, with `SSL_CERT_FILE` pointing to Render's system CA bundle. |
| `HIREFLOW_ENV` | `production` |
| `HIREFLOW_WEB_ROOT` | `frontend/dist`, relative to the repository root. |
| `PUBLIC_URL` | Defaults to Render's `RENDER_EXTERNAL_URL`. If using a custom domain, set this to the exact canonical HTTPS origin. |
| `CORS_ORIGINS` | Leave unset for the single origin. `PUBLIC_URL` is trusted for API writes automatically. |
| `VITE_API_URL` | Blank at build time so requests use the same origin. |
| `PORT` | Provided by Render. Keep the service bound to `0.0.0.0` on this port. |

## Create the first test account

After `/ready` reports success, open the `hireflow-test` project in Neon. Verify the branch and database in **Connect** match those used by Render. Use the direct URL for the same database to bootstrap a synthetic Super Admin from an administrator's machine.

From the project root in PowerShell 7, prepare the CLI if you have not already set up the backend:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

Run the following from the same directory. Paste the connection URL into the masked prompt and enter the site's actual HTTPS origin at the second prompt.

```powershell
$savedDatabaseUrl = $env:DATABASE_URL
$savedPublicUrl = $env:PUBLIC_URL
$savedHireFlowEnv = $env:HIREFLOW_ENV
$savedCaPath = $env:PGSSLROOTCERT
$caFile = New-TemporaryFile
try {
    $directUrl = (Read-Host 'Direct URL from your HireFlow Neon project' -MaskInput).Split('?')[0]
    if ($directUrl -notmatch '^postgres(ql)?://[^@/]+@([a-z0-9-]+\.)+neon\.tech(?::5432)?/[^/?#]+$' -or
        ([uri]$directUrl).Host -match '-pooler\.') {
        throw 'Expected a direct Neon database URL.'
    }
    @'
import ssl
import sys
from pathlib import Path

roots = ssl.create_default_context().get_ca_certs(binary_form=True)
if not roots:
    raise SystemExit("No trusted CA roots available")
Path(sys.argv[1]).write_text(
    "".join(ssl.DER_cert_to_PEM_cert(root) for root in roots), encoding="ascii"
)
'@ | .\.venv\Scripts\python.exe - $caFile.FullName
    if ($LASTEXITCODE -ne 0) { throw 'Could not load trusted Windows CA certificates.' }
    $env:PGSSLROOTCERT = $caFile.FullName
    $env:DATABASE_URL = "${directUrl}?sslmode=verify-full&channel_binding=require"
    $env:PUBLIC_URL = Read-Host 'HireFlow website HTTPS origin'
    $env:HIREFLOW_ENV = 'production'
    .\.venv\Scripts\python.exe -m alembic -c database/alembic.ini current --check-heads
    if ($LASTEXITCODE -ne 0) { throw 'Could not check the database revision.' }
    $testEmail = Read-Host 'Email address for the synthetic administrator'
    .\.venv\Scripts\python.exe -m backend create-user --name 'HireFlow Test Administrator' --email $testEmail --role SUPER_ADMIN
    if ($LASTEXITCODE -ne 0) { throw 'Test account creation failed.' }
} finally {
    $env:DATABASE_URL = $savedDatabaseUrl
    $env:PUBLIC_URL = $savedPublicUrl
    $env:HIREFLOW_ENV = $savedHireFlowEnv
    $env:PGSSLROOTCERT = $savedCaPath
    Remove-Variable directUrl -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $caFile.FullName
}
```

Expect Alembic to show the revision as `(head)` and the CLI to print `HireFlow account created` after you enter and confirm a unique test password. Repeat with the appropriate existing role if you need a synthetic tester before email is configured.

Use the same website URL for all teammates. They can sign in with individual test accounts without installing the repository, Node.js, Python or PostgreSQL.

## Email and workflow checks

Render Free web services block outbound SMTP on ports 25, 465 and 587. Use [Brevo Free](https://help.brevo.com/hc/en-us/articles/208589409-About-Brevo-s-pricing-plans) with STARTTLS on port 2525. In Brevo, verify a sender at **Settings → Senders, Domains & Dedicated IPs**, then open **SMTP & API → SMTP** and generate a HireFlow-specific SMTP key. Use a verified sender you control. Brevo may rewrite the From address for senders using domains such as Gmail. [Brevo sender authentication](https://help.brevo.com/hc/en-us/articles/16045394674066-Troubleshooting-Domain-authentication)

On the HireFlow web service's **Environment** tab in Render, add these variables and choose **Save, rebuild, and deploy** or **Save and deploy**. HireFlow negotiates STARTTLS and verifies the relay certificate itself. [Brevo SMTP configuration](https://help.brevo.com/hc/en-us/articles/7924908994450-Send-transactional-emails-using-Brevo-SMTP)

| Setting | Value |
| --- | --- |
| `SMTP_HOST` | `smtp-relay.brevo.com` |
| `SMTP_PORT` | `2525` |
| `SMTP_USER` | SMTP login from Brevo |
| `SMTP_PASSWORD` | Password from the dedicated Brevo SMTP key |
| `MAIL_FROM` | Verified sender email address |

Use addresses that authorized testers control. Click **Invite user** as the synthetic Super Admin and check the recipient's inbox and Brevo's transactional logs. Open the link and verify that it points to the Render HTTPS URL, completes registration and permits sign-in.

| Check | Expected result |
| --- | --- |
| Open the site and a direct dashboard URL in a private window | The site loads over HTTPS and protected routes require sign-in. An authenticated refresh loads the same dashboard. |
| Sign in from two laptops or browser profiles, then sign out in one profile | Each session has its own role permissions and sign-out revokes that session. |
| Invite a synthetic user after SMTP setup | The email points to the shared HTTPS origin. The invitee can create a password and sign in. Expired, invalid and previously consumed tokens are rejected. |
| Create a synthetic CRM requirement and test an administrator's approval | Authorized users see the same approved requirement and linked ATS job from separate sessions. |
| Publish a synthetic job, then register and apply from the candidate portal | A candidate can verify their email, apply, upload a synthetic PDF and view their own status. Authorized ATS users can download the resume. Signed-out and unrelated accounts cannot download it. |
| Move the test application through screening, interview and offer | ATS roles see the allowed pipeline changes, interview scheduling and dashboard totals. |
| Restart or redeploy the test service | `/ready` returns 200 again and both the synthetic records and their uploaded PDFs remain available to authorized sessions. |

Email verification, invitation delivery and password resets require actual SMTP delivery. Without it, use CLI-created synthetic team accounts for the rest of the smoke checks.

## Data and Free plan limits

- Keep the existing development database, its users, authentication records and candidate files on their original system. Start the shared test from the empty migrated schema, and create synthetic records through the app. Private candidate documents are stored in PostgreSQL and served through authenticated endpoints. The web service requires no persistent disk for them.
- Free web services can sleep after 15 minutes without inbound requests and can take about a minute to wake. The filesystem is ephemeral. The workspace shares its Free web instance hours and included bandwidth and build minutes across services. Check [Render's Free plan limits](https://render.com/docs/free) and the workspace's **Billing** page before deploying.
- Neon Free currently includes 1 GB of PostgreSQL storage, 100 compute-unit hours per month and 5 GB of monthly outbound transfer per project. Idle databases can scale to zero, so the first request can wait for both Render and Neon to wake. Review usage and keep a verified export of records you want to retain. [Neon plans](https://neon.com/docs/introduction/plans)

## Migrate existing records after approval

1. Obtain written authorization for the specific records, candidate documents, destination project, region and team access. The public synthetic test stays separate. Inventory the source revision, application schema, row counts and size using a read-only connection. Plan how to handle active sessions, invitation and recovery tokens, and pending mail before allowing cloud access.
2. Keep the encrypted local backup outside Git and verify it restores into a disposable PostgreSQL 18 database. When ready for cutover, capture a fresh consistent snapshot with PostgreSQL 18 `pg_dump -Fc`. Schedule a write pause if records must match the final source state. Keep the local database and its backup as the rollback copy.
3. Create a separate, empty, authorized Neon PostgreSQL 18 database. Use a temporary direct connection with certificate and hostname verification and channel binding. Keep credentials out of shell history and command arguments, for example with a restricted temporary PostgreSQL password file. Verify the destination host, database, version and absence of application tables before importing. Restore using `pg_restore --no-owner --no-acl --single-transaction --exit-on-error` with the destination role that will own the application tables. Run this restore before pointing the Render app at that database. [Neon import guide](https://neon.com/docs/import/migrate-from-postgres)
4. Compare migration revision, all table counts, sample document checksums, constraints and any sequence state. Check sign-in, role access and authorized document downloads before cutover. Pause the candidate mail worker with `HIREFLOW_CANDIDATE_MAIL_WORKER=false` before the first deploy against an imported database until the approved pending-mail policy is applied.
5. Update the authorized Render service's `DATABASE_URL` only after verification and deploy. Check `/ready` and run a multi-user smoke test. Roll back by reconnecting the service to its previous database and redeploying if the checks fail. Keep both verified backups and revoke temporary credentials after the cutover.
