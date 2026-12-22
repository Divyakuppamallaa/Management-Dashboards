# Automation API and event catalogue

This document is the coordination contract for the Automation Centre (Member 2), Visual Workflow Builder (Member 3), and backend engine (Member 1). JSON names use the existing HireFlow camelCase API convention. All endpoints require an authenticated staff session. Backend role and permission checks are authoritative.

## Global automation

`GET /api/automation/settings` returns `{ "enabled": true, "mode": "ASSISTED", "updatedAt": "..." }`.

`PATCH /api/automation/settings` accepts `{ "enabled": true, "mode": "FULL" }`. `mode` is one of `FULL`, `ASSISTED`, or `MANUAL`. Global OFF suppresses workflow dispatch only; manual CRM/ATS endpoints continue to operate normally.

## Workflows

- `GET /api/automation/workflows?page=1&limit=25` returns `{ items, total, page, limit }`.
- `POST /api/automation/workflows` accepts `{ name, description?, triggerEvent, triggerConfig?, enabled? }` and returns the workflow with `version` and `status`.
- `GET /api/automation/workflows/{workflowId}` returns metadata and the current immutable version.
- `PUT /api/automation/workflows/{workflowId}` creates a new immutable version from `{ name, description?, triggerEvent, triggerConfig?, actions, enabled? }`; prior versions and their execution history remain unchanged.
- `POST /api/automation/workflows/{workflowId}/activate` makes the selected saved version eligible for new events.
- `POST /api/automation/workflows/{workflowId}/pause` disables dispatch for the workflow.
- `DELETE /api/automation/workflows/{workflowId}` archives the workflow; versions and execution records are retained.

Example create body:

```json
{
  "name": "Interview stage notice",
  "triggerEvent": "ats.application.stage_changed",
  "triggerConfig": {
    "logic": "AND",
    "conditions": [
      { "field": "stage", "operator": "eq", "value": "Interview" },
      { "field": "previousStage", "operator": "neq", "value": "Interview" }
    ]
  },
  "actions": [
    { "type": "delay", "config": { "seconds": 60 } },
    { "type": "notify", "config": { "recipientIds": ["staff-user-id"], "message": "Application moved to interview", "requiresApproval": true } }
  ]
}
```

An action is `{ "type": "notify", "config": { "recipientIds": ["..."], "message": "...", "path"?: "/ats/...", "requiresApproval"?: true } }`, `{ "type": "email", "config": { "recipientId": "...", "subject": "...", "message": "...", "path"?: "/ats/...", "requiresApproval"?: true } }`, or `{ "type": "delay", "config": { "seconds": 1 } }` (1 second to 30 days). Action schemas are validated by the server. Unsupported action types, event names, and invalid targets return 422.

`triggerConfig` may be an empty object, a legacy field equality map, or `{ "logic": "AND" | "OR", "conditions": [{ "field": "stage", "operator": "eq", "value": "Interview" }] }`. Supported operators are `eq`, `neq`, `in`, `contains`, `gt`, `gte`, `lt`, `lte`, and `exists`. A field path refers to a top-level event payload property.

## Runs and approvals

- `GET /api/automation/runs?status=&workflowId=&page=1&limit=25` returns paged run summaries.
- `GET /api/automation/runs/{runId}` returns event, immutable workflow version, action results, timestamps, and failure details.
- `POST /api/automation/runs/{runId}/pause` pauses a pending run.
- `POST /api/automation/runs/{runId}/resume` resumes a paused run.
- `POST /api/automation/runs/{runId}/retry` queues a failed run for another attempt.
- `GET /api/automation/approvals?status=awaiting_approval&page=1&limit=25` returns approval-required actions.
- `POST /api/automation/approvals/{approvalId}/approve` accepts `{ "decisionNote"?: "..." }`.
- `POST /api/automation/approvals/{approvalId}/reject` accepts `{ "decisionNote"?: "..." }`.
- `POST /api/automation/runs/{runId}/actions/{actionId}/execute` accepts `{ "decisionNote"?: "..." }` to explicitly execute one MANUAL action after a staff member requests it.

In `FULL`, configured and permitted actions run automatically. In `ASSISTED`, approval-required actions wait for an authorized approver; other permitted actions run automatically. In `MANUAL`, no workflow action executes automatically. Approval decisions never bypass current backend permissions.

## Event envelope and reliability

The backend persists an event before dispatch. Producers supply a stable `eventKey` for the domain change; `(eventName, eventKey)` is unique. The shared `publish_event` function returns `{ "eventId": "...", "runIds": ["..."] }`; duplicate publication returns the same persisted event and run IDs and creates no new runs. With global automation disabled, `runIds` is empty. Envelope: `{ eventName, eventKey, occurredAt, actorId?, entityType, entityId, payload }`. Payloads contain only fields needed by configured workflow triggers/actions; do not include passwords, session tokens, or document contents.

Workers claim due work in the database with row locking / skip-locked semantics on PostgreSQL and the existing SQLite immediate-transaction approach for local development. The existing action record retains the latest status/result and attempt count; each execution or retry also appends an `attemptLogs` entry with status, timestamps, result, and failure details. Delivery integrations must use the durable action record as their idempotency key.

## Initial event catalogue

| Event name | Entity | Initial payload fields | Integration point owner |
| --- | --- | --- | --- |
| `crm.company.created` | company | `companyId`, `name`, `status` | CRM route owner |
| `crm.company.updated` | company | `companyId`, `name`, `status`, `changedFields` | CRM route owner |
| `crm.lead.created` | lead | `leadId`, `name`, `stage`, `companyId?` | CRM route owner |
| `crm.lead.stage_changed` | lead | `leadId`, `previousStage`, `stage`, `companyId?` | CRM route owner |
| `crm.deal.stage_changed` | deal | `dealId`, `previousStage`, `stage`, `companyId` | CRM route owner |
| `ats.job.published` | job | `jobId`, `name`, `companyId`, `recruiterId?`, `managerId?` | ATS route owner |
| `ats.application.created` | application | `applicationId`, `jobId`, `candidateId`, `stage` | ATS route owner |
| `ats.application.stage_changed` | application | `applicationId`, `jobId`, `candidateId`, `previousStage`, `stage` | ATS route owner |
| `ats.interview.scheduled` | interview | `interviewId`, `applicationId`, `interviewerId`, `startsAt`, `endsAt` | ATS route owner |
| `ats.interview.status_changed` | interview | `interviewId`, `applicationId`, `previousStatus`, `status` | ATS route owner |

Event publication must be in the same database transaction as the domain mutation. Producers should call a shared backend publisher with the stable source record/version key; they must not make network calls inside CRM/ATS transactions.

Backend producer example (the owner of the domain route supplies the final event key):

```python
publish_event(
    db,
    event_name="ats.application.stage_changed",
    event_key=f"application:{application_id}:stage:{stage_event_id}",
    entity_type="application",
    entity_id=application_id,
    actor_id=user.id,
    payload={"applicationId": application_id, "previousStage": previous_stage, "stage": new_stage},
)
```

## Initial permissions

Every HTTP endpoint under `/api/automation` requires an authenticated, active `ADMIN` or `SUPER_ADMIN` actor; other roles receive `403` for reads and writes alike. Workflow recipients must be active users when a workflow definition is saved and are checked again at execution time. The backend does not currently apply CRM/ATS resource-specific recipient scopes to automation actions. Global automation settings control workflow execution only and do not disable normal manual CRM/ATS functionality.

## Coordination changes

Additions or renames to event names, action types, endpoint fields, or global-mode semantics require updating this contract before frontend integration. CRM/ATS event producers are intentionally not added as part of the initial contract stage; their owners should integrate after agreeing on the stable event keys and transaction boundaries above.
