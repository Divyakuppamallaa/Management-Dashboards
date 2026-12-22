# Member 6 — Candidate and Resume Management

Feature branch `feature/member-6-candidate-resume-management` based on `960d011` from `origin/main` (18 December 2026). The local checkout was clean at the start of this assignment. The pre-existing whitespace edit was already preserved in a Git stash during the preceding update. This report covers the React/Vite, FastAPI, SQLAlchemy and PostgreSQL implementation.

See [final pre-merge review](MEMBER_6_PRE_MERGE_REVIEW.md) for the subsequent security hardening, regression verification and merge blockers.

## Initial audit and gap analysis

The ATS candidate directory already used the shared resource editor, search, sorting, and paginated CRUD APIs. Candidates have UUIDs, an optional CRM contact and verified user account link. Applications use a unique candidate/job pair, retain stage history, and may reference the immutable version of a resume submitted by a candidate. Hiring managers have candidate access through their assigned jobs, while candidates have an independent session and access to their own records.

| Feature | Initial status | Existing implementation | Required change | Priority |
|---|---|---|---|---|
| Candidate listing and search | Partial | `AtsRecords.jsx`, `records.py` | Skills, experience, status, availability, category, job and resume filters | High |
| Profile management | Partial | `CandidateProfile`, `Candidate` and portal profile editor | Education details, work history, availability, staff category and status, complete read view | High |
| Candidate application history | Partial | Existing ATS application service and portal timeline | Candidate-filtered history in the ATS profile | High |
| Resume upload and retrieval | Partial | Portal database documents and staff S3 documents | Unified staff document view, private database fallback and consistent validation | High |
| Resume parsing | Partial | Screening reads text for its existing criterion review | Structured PDF/DOCX extraction, status and correction independent of screening | High |
| Duplicate detection | Partial | Unique case-folded candidate email and account linking | Indexed normalized phone detection and clear conflict feedback | High |
| Candidate–job matching | Partial | Member 7 screening has its own approved review process and 75% threshold | Advisory profile-based matching in the candidate directory | High |
| Talent pool | Partial | Candidate directory | Extend the directory with categories, availability and job comparison | High |
| Candidate portal | Implemented | Verified registration, jobs, login, applications, notification and interview/assessment pages | Extend profile and resume experience and verify regressions | High |
| Automation integration | Missing contract | No central approved automation API/event contract found in this base | Await Member 1 and document integration points | Dependency |
| Preferred job skills | Missing writer contract | Job provides `skills`, `experienceMin`, `experienceMax`, `qualification` | Coordinate its explicit representation with Member 5 | Dependency |

The baseline backend suite passed **53/53** tests on disposable SQLite databases. The four Candidate Portal tests passed separately. Frontend lint and the production build passed before implementation.

## Implementation

### Candidate directory and talent pool

- The existing candidate list endpoint now accepts status, skill, experience range, availability, category, job and resume filters. The total and pagination are calculated using the same SQL conditions. A selected job shows its applicants by default. Recruiters can include the rest of their authorized candidate pool for advisory comparison.
- The existing profile editor supports education details, work experience, availability, staff-managed status and talent category. The profile details show education, professional experience, summary, application history, possible phone duplicates and matching explanations.
- Normalized email remains unique in the database. A friendly 409 conflict response handles the ordinary duplicate case, with the database constraint protecting concurrent submissions. Phone normalization removes formatting and an international `00` prefix without assuming a calling country. Shared phone numbers may identify different people, so the directory flags potential duplicates without merging, deleting, or preventing these profiles. Hiring managers see only matching records within their existing scope.
- The ATS application's existing list endpoint supports `candidate_id`, allowing a candidate's paginated history to retain original application and resume IDs, stages and job relationships.

### Resume management

- Portal resumes use the existing `candidate_documents` table and storage lifecycle. Staff use the existing S3 document service when a bucket is configured. Local staff uploads use the same private database document storage with an explicit staff origin and remain separate from the candidate's current resume. Production requires its private S3 bucket for staff uploads and returns 503 if storage is unavailable. Submitted portal resumes appear in the staff document view when the actor can access an associated application. A private, unsubmitted portal resume is only available to its owner.
- PDF and DOCX validation checks format, size and content. Upload limits remain configurable for the portal (default 5 MiB) and 10 MiB for staff documents, with a bounded allowance for multipart framing. Staff multipart bodies are authorized before parsing and streamed against the size limit, and temporary multipart files are closed after reading. Existing legacy DOC uploads remain compatible and report unsupported automatic extraction. Archive entries are read directly without extracting files to filesystem paths or executing document content. PDF extraction uses the existing `pypdf` dependency with per-extraction resource limits and external image decoding disabled. DOCX text is read from a bounded XML member with archive checks and DTD/entity declarations rejected, including UTF-16 declarations. Extraction is limited to the first 30 PDF pages or a bounded DOCX XML member and 100,000 characters of text.
- Parsing records a status (`Parsed`, `Unreadable`, `Failed`, `Unsupported`, or `Not parsed` for legacy records) and, where recognized, name, email, phone, skills, education, work history and explicitly stated experience years. A readable document with no identifiable fields still reports `Parsed` with empty fields. Failed or unreadable extraction is independent of application submission.
- Staff and candidates can review and correct their authorized extraction. Original extracted values and the reviewed values are retained separately. Re-parsing preserves the saved review. Portal parsing and review require the current resume ID and reject a stale tab with 409 when a candidate has replaced the file. The browser also supplies the expected ID for current-resume download and removal. The source document is retained according to the existing resume-version lifecycle. Reviews do not automatically alter candidate profile or verified account information. Candidate and staff-facing forms render the data as text. S3 download links request private, no-store caching and retain the existing five-minute lifetime.

### Advisory matching proposal

The candidate's declared profile is evaluated against the approved job data already present in HireFlow. Skills are split on commas, semicolons and newlines and matched by normalized full skill names. Preferred skills are supported by the scoring service when a future approved job contract provides the field. Current job input does not persist preferred skills.

| Factor | Proposed default weight | Score rule |
|---|---:|---|
| Required skills | 60 | Percentage of listed required skills present in the candidate profile |
| Preferred skills | 20 | Percentage of distinct preferred skills present, when supplied by the job contract |
| Minimum experience | 15 | Candidate years divided by required minimum, capped at 100% |
| Required qualification | 5 | 100% for an exact normalized qualification match, otherwise 0% pending human review |

The score is `sum(weight × factor percentage) / sum(applicable weights)`, rounded to two decimal places. Only factors specified by the job contribute to the denominator. Missing candidate information contributes zero for the corresponding specified factor. A job with no criteria returns `null` instead of an arbitrary score. Scores and explanations exclude personal or protected characteristics. The experience maximum is available in job data for the existing workflows. The advisory score evaluates the stated minimum and does not penalize additional experience.

`HIREFLOW_CANDIDATE_MATCH_WEIGHTS=60,20,15,5` configures the four positive integer weights, which must total 100. These are proposed defaults for team review. The existing screening requirement uses at least 75%, so the directory reports an advisory `meetsThreshold` at 75%. No application is advanced or rejected automatically and Member 7's screening calculation and transitions are independent.

## Database migration

`20261221_candidate_resume` follows `20261218_company_verification`.

| Table | Change |
|---|---|
| `hireflow_ats.candidates` | Nullable `phoneKey` (15 digits) and index `ix_hf_candidates_phoneKey`; existing valid values are backfilled from profile JSON |
| `hireflow_ats.candidate_documents` | Nullable JSON `parseResult` and `origin` with existing documents defaulted to `portal` |
| `hireflow_ats.candidateDocuments` | Nullable JSON `parseResult` for existing S3 document records |

The migration is additive, uses the established schemas and preserves existing documents, identities and application relationships. Previously uploaded documents can be parsed on demand. The existing email uniqueness, application uniqueness and foreign key constraints remain in use. Downgrading removes the new extraction and normalized-phone columns, so existing development databases should be backed up before any downgrade.

## API reference

All routes below use the application's existing cookie sessions and role enforcement. ATS reads are available to administrators, recruiters and scoped hiring managers. Mutations require an ATS writer or the owning candidate in the Candidate Portal. A 403 indicates an unauthorized role; scoped or missing resources return 404. Validation and conflicts use existing 422/409 conventions. Upload errors may also use 400, 413, 415 or 502/503 for storage failures.

| Method and route | Purpose |
|---|---|
| `GET /api/ats/candidates/` | Filtered and paginated candidate directory with `hasResume`, `potentialDuplicates` and optional `match` |
| `POST /api/ats/candidates/`, `PUT /api/ats/candidates/{id}` | Existing create/update with candidate-specific fields and email conflict checking |
| `GET /api/ats/candidates/{id}` | Existing candidate detail, extended profile fields |
| `GET /api/ats/candidates/{id}/duplicates` | Authorized potential phone matches (up to 100 identifiers and names) |
| `GET /api/ats/candidates/{id}/match/{jobId}` | Explainable advisory score for an authorized candidate and job |
| `GET /api/ats/applications?candidate_id={id}&page=1&limit=5` | Existing application list filtered by candidate |
| `GET/POST /api/ats/candidates/{id}/documents` | Private staff document listing and multipart file upload |
| `GET /api/ats/candidates/{id}/documents/{documentId}/download` | Authorized binary download or short-lived S3 redirect |
| `POST /api/ats/candidates/{id}/documents/{documentId}/parse` | Parse an existing authorized document |
| `PUT /api/ats/candidates/{id}/documents/{documentId}/extraction` | Review parsed fields |
| `GET/PUT /api/candidate/profile`, `PUT /api/candidate/profile/details` | Existing own-profile routes with additional fields |
| `GET/POST /api/candidate/resume` | Existing own-resume routes, with `parseResult` included |
| `POST /api/candidate/resume/parse?resume_id={id}` | Parse the expected current own resume |
| `PUT /api/candidate/resume/extraction?resume_id={id}` | Review the expected current own resume's extracted information |
| `GET /api/candidate/resume/download`, `DELETE /api/candidate/resume` | Existing own-resume operations accept the optional `resume_id` version guard |

The directory accepts `q`, `status`, `sort`, `page`, `limit`, `job_id`, `include_pool`, `skill`, `min_experience`, `max_experience`, `availability`, `category` and `has_resume`. Optional text filters use case-insensitive containment. The `hasResume` indicator means an authorized submitted resume or staff document is recorded on file. Historical staff document records lack a separate resume-versus-other-document classification, and remote retrieval requires configured storage. The match option returns a score for the chosen job. An example filter request using synthetic data is shown below.

```http
GET /api/ats/candidates/?skill=Python&min_experience=2&availability=Available&page=1&limit=25
```

Response excerpt (`items` also includes existing profile, relationship and timestamps):

```json
{
  "items": [{"id": "7b0892df-6c31-49a0-94ef-f1ca4182d93c", "name": "Example Candidate", "candidateStatus": "Active", "availability": "Available", "hasResume": true, "potentialDuplicates": 0, "match": null}],
  "page": 1, "pageSize": 25, "total": 1
}
```

An authorized match response example for a synthetic candidate with complete required skills and missing minimum experience:

```json
{
  "candidateId": "7b0892df-6c31-49a0-94ef-f1ca4182d93c",
  "jobId": "7aaf8f53-9155-43a0-a055-41cb0d02be72",
  "score": 80.0,
  "matchedSkills": ["Python", "SQL"], "missingSkills": [],
  "matchedPreferredSkills": [], "missingPreferredSkills": [],
  "factors": [
    {"criterion": "Required skills", "weight": 60, "earnedPercent": 100, "explanation": "2 of 2 listed skills match the candidate profile"},
    {"criterion": "Minimum experience", "weight": 15, "earnedPercent": 0, "explanation": "Experience is missing from the candidate profile"}
  ],
  "meetsThreshold": true, "threshold": 75
}
```

Staff upload multipart field `file`. The Candidate Portal uploads raw PDF/DOCX bytes to `POST /api/candidate/resume?filename=resume.pdf` with the document's media type. Both return parsing metadata. A review request for either extraction endpoint uses this structure:

```json
{
  "name": "Example Candidate", "email": "candidate@example.com", "phone": "+1 555 123 4567",
  "skills": ["Python", "SQL"], "education": "BSc", "experience": "Software development", "yearsExperience": 3
}
```

The response retains `status`, `message`, `extracted`, `reviewed` and `reviewedAt`. The parsed data is distinct from the verified candidate profile and from the submitted file. The portal extraction and parsing requests require `resume_id` from `GET /api/candidate/resume` to bind the operation to that version.

## Files changed

| Area | Files |
|---|---|
| Backend directory and matching | `backend/candidate_directory.py`, `backend/candidate_identity.py`, `backend/candidate_matching.py`, `backend/ats_api.py`, `backend/records.py`, `backend/contracts.py`, `backend/config.py`, `backend/main.py` |
| Backend resumes and portal | `backend/resume_parser.py`, `backend/document_api.py`, `backend/candidate_documents.py`, `backend/candidate_api.py` |
| Database | `backend/schema.py`, `database/migrations/versions/20261221_candidate_resume.py` |
| Frontend | `frontend/src/ats/AtsRecords.jsx`, `frontend/src/ats/recordsConfig.js`, `frontend/src/ats/CandidateDetails.jsx`, `frontend/src/candidate/CandidateWorkspace.jsx`, `frontend/src/candidate/ResumeExtraction.jsx` |
| QA | `tests/test_member6_candidates.py`, `tests/candidate_browser_smoke.py`, `tests/candidate_browser_smoke.cjs` |

## Team handover

| Member | Contract and integration needed |
|---|---|
| 1 — Global Automation | Confirm the central event emitter/outbox contract for verified candidate registration, application creation, authorized resume upload, parsing completion/failure and matching completion. Existing integration points are `claim_verified_profile`, `submit_application`/`add_application`, the two upload handlers, `parse_resume` and candidate matching. Emit only after committed writes under the approved central idempotency and privacy contract. Matching is currently a deterministic read calculation. Do not emit persistent events on every page refresh until the central contract defines a completion boundary. No independent engine was added. |
| 5 — Job Management | Verify the current UUID `jobId`, `skills`, `experienceMin`, `qualification`, status, recruiter ID and manager ID contracts. Agree on durable preferred-skill criteria and an authorized method of attaching a staff-uploaded document to an ATS-created application before changing that application flow. |
| 7 — Screening and Interviews | Use `candidateId`, `applicationId`, `jobId`, application stage and `resumeId` from the existing application resource. The authorized candidate details, document listing, submitted-resume download and advisory match endpoints give the profile, resume reference and score. Staff-uploaded document IDs are available via the document API. The existing HR-controlled screening review and assessment contracts continue to govern exam eligibility and interviews. |
| 11 — Architecture, Integration and QA | Review the additive migration and role scope, confirm the preferred-skills and automation contracts with the team, validate scoring defaults, approve deployment planning separately and review the feature branch's test evidence. |

## Verification and limitations

Verification uses synthetic records and dedicated databases. The project-local and production databases were excluded from test execution. The mock S3 integration exercises the existing interface with encryption and short-lived links. The shared cloud bucket was not contacted. OCR is unavailable, and scanned, encrypted or damaged resumes may require manual review. Extraction uses bounded text heuristics and captures identifiable information where available. It does not infer qualifications, experience or skills when evidence is unclear. Equivalent qualification and skill synonyms require human review or a team-approved mapping. Real cloud storage and automation contract integration require the corresponding team environments and approvals.

### Test results (21 December 2026)

| Check | Passed | Failed | Evidence |
|---|---:|---:|---|
| Original `main` SQLite regression baseline | 53 | 0 | Existing `tests/` suite |
| New and existing SQLite regression suite | 60 | 0 | Seven new Member 6 tests included |
| New and existing PostgreSQL regression suite | 54 | 6 | Separate loopback cluster with disposable test databases |
| Original `main` PostgreSQL reproduction of the six failing tests | 0 | 6 | Clean archive of commit `960d011` with the same isolated cluster |
| Final targeted Candidate Portal and Member 6 suite (SQLite) | 11 | 0 | Registration, application lifecycle, directory, parsing, matching, scopes, migration, mocked S3 |
| Final targeted Candidate Portal and Member 6 suite (PostgreSQL) | 11 | 0 | Same scenarios with actual PostgreSQL storage and migrations |
| Frontend lint | 1 | 0 | `npm run lint` |
| Frontend production build | 1 | 0 | `npm run build` |
| Chromium invitations and recruitment browser smoke | 2 | 0 | Verified registration, browser profile editing, resume upload and review, download, job search and application, directory filtering and 100% job comparison, application history, interview visibility, notifications and role boundaries |
| Local development startup | 1 | 0 | Existing development database backed up, additive migration applied, `/ready` confirmed connected and candidate frontend returned HTTP 200 |

The SQLite suite reports the pre-existing Starlette deprecation and SQLite expression-index reflection warnings. The frontend build reports an existing large-chunk warning. Six PostgreSQL migration regressions reproduce identically on the untouched base code. The UUID migration test still tries to inspect the later `hf_company_verification_events` table before that table exists. Five other migration checks report an existing Alembic metadata discrepancy in the company registration `uq_hf_company_registrations_gstin` expression index. These are team-owned issues for Member 11 and the company-verification owner to resolve. The new Member 6 migration's data-preservation test passes on both engines.

Screenshots captured from the browser test are stored locally under `.hireflow-local/member6-screenshots/` (synthetic candidate data only): `candidate-directory.png`, `candidate-details.png` and `candidate-resume-review.png`.

The updated feature branch is running locally at `http://127.0.0.1:5174`. The launcher saved a pre-migration development backup as `.hireflow-local/before-20261221T091224555369Z.dump` and confirmed revision `20261221_candidate_resume`. A temporary synthetic test-cluster credential appeared in a pytest failure traceback and was immediately rotated. Test credentials, database dumps, screenshots and environment files are excluded from tracked changes.

### Final requirement status

| Requirement | Implementation status | Test status | Dependency | Remaining work |
|---|---|---|---|---|
| Candidate directory, filtering and pagination | Completed and verified | SQLite, PostgreSQL, Chromium passed | Existing ATS resource model | — |
| Profile fields and authorized updates | Completed and verified | Both DB engines and browser passed | Existing verified account link | — |
| Candidate application history and role scoping | Completed and verified | API and Chromium passed | Existing ATS application and job IDs | — |
| PDF/DOCX storage, parsing and authorized review | Completed and verified | PDF/DOCX, failure, correction and download tests passed; browser review passed | Existing DB and document storage | Manual review for difficult documents |
| S3 interoperability | Implemented but not verified with external storage | Mocked upload, parse and download passed | Storage owner / approved cloud environment | Real infrastructure verification |
| Duplicate candidate detection and concurrent email conflicts | Completed and verified | Both DB engines passed | Existing candidate uniqueness constraint | Human review of shared phone numbers |
| Advisory scoring, missing criteria and repeatability | Completed and verified | API, unit and Chromium passed | Existing job data | Team review of proposed weights |
| Preferred job skills | Blocked by dependency | Scoring service exercised with preferred criteria | Member 5 | Approved job-field persistence and editor contract |
| Talent pool management in existing directory | Completed and verified | Filters and totals passed on both DB engines | Existing candidate access scope | — |
| Candidate Portal recruitment workflow | Completed and verified | Existing and extended API tests, browser workflow passed | Existing published-job and screening contracts | — |
| Protected resume access and application uniqueness | Completed and verified | Both DB engines and browser passed | Existing consent and unique application constraint | — |
| Member 6 database migration | Completed and verified | Data-preservation test passed on both DB engines | Alembic | — |
| Full PostgreSQL migration regression | Partially completed | 54 passed, 6 base-code failures reproduced | Member 11 and company verification owner | Resolve original migration test/index discrepancy |
| Central automation events | Blocked by dependency | Integration points identified | Member 1 | Approved event and delivery contracts |
| Attachment of staff documents to manually created applications | Blocked by dependency | Staff document access and existing portal submission tested | Members 5 and 7 | Agree on application-document association and consent semantics |

## Run and verify locally

From the repository folder in VS Code PowerShell, check out the feature branch. Use a local development database or the isolated test cluster. Install dependencies and build with the existing launcher. For an existing local database, the launcher performs a backup and applies outstanding migrations before starting. Stop any previous HireFlow instance first.

```powershell
git switch feature/member-6-candidate-resume-management
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\Start-HireFlow.ps1 -Build
```

Open `http://127.0.0.1:5174`, sign in as an authorized recruiter and open **Candidates**. Choose a job, filter by skills, availability or experience, open a profile, upload a synthetic PDF/DOCX and review its extracted details. To test the Candidate Portal, use a verified synthetic candidate and a published active job. Test migration and PostgreSQL integration against a separate test database role allowed to create unique disposable databases.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
# Set HIREFLOW_TEST_DATABASE_URL to the isolated test database connection before rerunning.
.\.venv\Scripts\python.exe -m pytest -q tests
Push-Location frontend
npm.cmd run lint
npm.cmd run build
Pop-Location
```

For browser smoke verification, install Playwright in an isolated test-tool folder or make its module available through `PLAYWRIGHT_MODULE`, use Chromium, set `HIREFLOW_TEST_DATABASE_URL` to the isolated PostgreSQL test cluster, and run `.\.venv\Scripts\python.exe -m tests.candidate_browser_smoke`. `HIREFLOW_MEMBER6_SCREENSHOTS` optionally identifies a directory for synthetic screenshots.

## Proposed pull request

Implementation commits on `feature/member-6-candidate-resume-management`:

- `b92b75c` — Implement candidate directory, resume parsing and matching APIs.
- `f3bae92` — Extend candidate workspace and verify resume workflows in Chromium.

This implementation report is included in a separate documentation commit.

**Title:** Member 6 — Candidate directory, resume extraction and explainable matching

**Description:** Extends the existing HireFlow ATS candidate directory and portal with talent-pool filters, complete profile details, role-scoped application history, indexed normalized-phone duplicate indicators, private PDF/DOCX storage and extraction review, and configurable advisory job matching. Includes an additive Alembic migration, synthetic backend/PostgreSQL verification and browser smoke coverage. Preferred skills and the central automation integration await their team contracts. The feature branch is intended for review and approval before any push or merge.
