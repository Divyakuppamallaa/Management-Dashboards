# CRM dashboard reconciliation

## Definitions

All totals count records, not monetary amounts or the number of records on a single page.

| Dashboard group | Definition | Drill-down API |
| --- | --- | --- |
| Deal pipeline | Every visible deal, grouped by its current stage, including Won and Lost. | `GET /api/deals/?status=Won` (the frontend maps its `stage` URL parameter to `status`) |
| Leads by source | Every visible lead, grouped by the exact source. Null, missing, or empty sources belong to Unspecified; custom sources are not merged into Other. | `GET /api/leads/?source=Unspecified` |
| Pending follow-ups | Every visible activity whose status is not Done, regardless of kind, grouped by due date rather than reminder date or lead follow-up date. | `GET /api/activities/?followup=Overdue&as_of=2026-12-17` |

Follow-up buckets are mutually exclusive: Overdue (before the selected date),
Today (on the selected date), Upcoming (after the selected date), Unscheduled
(no due date). Completed activities never appear in these buckets. Include the
same `as_of` calendar date in the summary and activity list when comparing
them. If omitted, both APIs use the signed-in user's saved timezone, with UTC
as a fallback when timezone data is unavailable. The existing frontend uses
its browser's calendar day and sends it explicitly to the activity list.

All existing CRM record access is workspace-wide for Super Admin, Admin and
CRM User. Owner is a display field, not an authorization scope. ATS-only
roles and candidates cannot view these totals, lists or the CRM workspace.
Unauthenticated requests return 401; signed-in users without CRM access receive
403. Reports and lists use the same Resource read-role checks and row scopes.

## Updated backend endpoints

- `GET /api/crm/dashboard-summary?as_of=2026-12-17`: returns `asOf`,
  `totalDeals`, `dealStages` (stage/count pairs), `totalLeads`, `leadSources`
  (source/count pairs), `totalPendingFollowUps`, and `followUpGroups` (group/count
  pairs). Includes zero-count standard buckets and any custom sources.
- `GET /api/reports/deals-by-stage`: existing stage/count array, now also uses
  the list resource's permission and scope.
- `GET /api/reports/leads-by-source`: new source/count array including standard
  zero-count sources, Unspecified, and custom sources.
- `GET /api/reports/activities?as_of=2026-12-17`: retains the previous totals,
  also returns `asOf` and all `followUpGroups`. All totals use the same activity
  grouping as the paginated list.
- `GET /api/crm/workspace`: preserves its response and existing frontend, using
  the same resource access rules as record lists.

The dashboard summary is unfiltered apart from the viewer's access and
selected calendar day. Each bucket matches the corresponding filtered list's
`total` across every page (with no extra search or status restriction).
Additional filters on the list intentionally narrow the results. Data normally
reflects the current database; records modified between separate requests may
legitimately change the totals.

No new database schema, migration, or frontend change is required.

## Regression checks

From the project root, after installing backend/requirements-dev.txt:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_platform.py -k "crm_dashboard or crm_followup_default_day or crm_workflows"
```

The tests cover empty datasets, more than 100 matching deals, all stages,
custom/blank sources, all four follow-up groups, legacy empty dates, completed
activity exclusions, edits/deletes, different reference dates, timezone
boundaries, and all authenticated roles. For PostgreSQL testing, set
`HIREFLOW_TEST_DATABASE_URL` to a PostgreSQL **test** instance where the
integration fixture can create and drop its isolated test database.
