# Member 6 — Final pre-merge review

- **Review date** — 21 December 2026
- **Branch** — `feature/member-6-candidate-resume-management`
- **Verified GitHub main** — `960d0118c3685047c4e4968ecd2362914de5f5e1`

The original branch contained three local commits and 23 changed files. `origin/main` was fetched and remained the exact branch ancestor. This review covers the original work allocation, the original commits, the review hardening changes, and the existing shared application contracts. The reviewed feature branch is eligible for a pull request for peer review after the owner approves pushing. Final merge approval remains conditional on the inherited regression and security issues and the applicable team contracts described below.

## Original commit and file review

| Commit | Original files | Reviewed areas |
|---|---:|---|
| `b92b75c` — candidate directory, resume parsing and matching APIs | 15 | Candidate API contracts, identity, role scope, upload, downloads, matching calculation, schema, migration, backend tests |
| `f3bae92` — candidate workspace and resume browser workflows | 7 | Candidate UI and portal, browser harness, request handling, loading and feedback, navigation |
| `3e70aa1` — implementation, QA and handover | 1 | Work allocation, APIs, test evidence, limits and dependency handovers |

| Reviewed files | Finding |
|---|---|
| `backend/ats_api.py`, `backend/records.py` | Existing ATS roles, scoped application lists, unique email conflict handling, generic CRUD compatibility and indexed phone updates reviewed |
| `backend/candidate_api.py`, `backend/candidate_documents.py` | Candidate sessions, private resume ownership, submitted version retention, binary response headers, stale-version operations and application consent reviewed |
| `backend/candidate_directory.py`, `backend/candidate_identity.py`, `backend/candidate_matching.py` | Scoped directory, filters, pagination, duplicate indicators, non-sensitive deterministic matching, score bounds and missing-input behavior reviewed |
| `backend/document_api.py`, `backend/resume_parser.py` | Authorized multipart parsing, upload limits, S3 interface, privacy, document validation, bounded extraction and review persistence reviewed |
| `backend/config.py`, `backend/contracts.py`, `backend/main.py` | Matching config, strict request types, router compatibility, existing session and origin middleware reviewed |
| `backend/schema.py`, `database/migrations/versions/20261221_candidate_resume.py` | Additive migration, existing schema names, phone index, storage metadata, constraints and application relationship preservation reviewed |
| `frontend/src/ats/AtsRecords.jsx`, `frontend/src/ats/CandidateDetails.jsx`, `frontend/src/ats/recordsConfig.js` | Candidate directory, filtering, talent categories, details, matching, history and retained document panel reviewed |
| `frontend/src/candidate/CandidateWorkspace.jsx`, `frontend/src/candidate/ResumeExtraction.jsx` | Portal profile, resume version selectors, extraction form, authorized actions and loading/error handling reviewed |
| `tests/test_member6_candidates.py`, `tests/candidate_browser_smoke.py`, `tests/candidate_browser_smoke.cjs` | Synthetic API, migration and browser workflows reviewed and expanded |
| `docs/MEMBER_6_CANDIDATE_RESUME.md` | All initial audit/evidence, API details and Members 1, 5, 7 and 11 handover reviewed and updated for review fixes |

## Findings addressed during the review

| Finding | Resolution |
|---|---|
| Staff multipart uploads were parsed before role checks and could spool a larger request before the application enforced its file limit. | Authorize the actor and candidate first, enforce the total streamed multipart and file limits, and close temporary form files. Preserve the existing multipart API contract. |
| A candidate with an older browser tab could review or reparse a newly replaced resume. | Require the expected current resume ID on the new parse/review routes. The browser also supplies it for current download and removal. A mismatch returns 409. Existing download/delete callers retain their optional-ID behavior. |
| Long untrusted text could cause excessive email regex backtracking, and older parser checks did not cover UTF-16 XML declarations. | Bound email matching, reject DTD/entity declarations in UTF-16/32 XML as well as UTF-8, limit PDF decoding and page-tree work in the parser's own execution context, and disable the optional external image decoder. |
| Resume contact extraction could mistake an unlabeled employment date range for a phone number. | Prefer explicitly labeled contact numbers and require longer contact-style numbers for unlabeled text near the document header. |
| A missing production S3 configuration could silently initiate database storage, and S3 initialization failures could produce a generic server error. | Restrict staff database fallback to local development, return 503 for unavailable production storage, and use private no-store caching in the existing expiring S3 downloads. |
| Match response bounds and non-UI role boundaries needed additional evidence. | Enforce Pydantic factor and score bounds; test the exact 75% threshold, distinct skills, cross-candidate document IDs, hiring-manager job-specific resume isolation and secure response headers. |
| The directory's availability label could overstate the meaning of a staff attachment since the existing document model lacks type classification. | Label the indicator as a resume/document on file. Preserve the existing `hasResume` API and the authorized record scope. |
| Migration verification needed to include the already deployed S3 metadata and application/identity relationships. | Test upgrade from the current main head while preserving pre-existing candidate account linkage, normalized email, resume bytes, S3 object metadata and application-stage/resume references on both DB engines. |

Review changes are limited to Member 6 code, its tests and handover documentation. The existing Alembic revision was reviewed and remains additive. No extra schema revision is required for the hardening changes.

## Original work-allocation coverage

| Requirement | Review result | Evidence or remaining dependency |
|---|---|---|
| Initial audit and gap analysis | PASS | Original implementation report and three commits reviewed against the original assignment |
| Candidate directory, status, skills, experience, search, job filtering, resume indication, totals and pagination | PASS | Directory checked with paginated tests, job scope, talent filtering and browser match display |
| Profile, contact, professional summary, education, work experience, availability and application history | PASS | Authorized create/update and browser profile workflows, preserved application references |
| PDF/DOCX upload, size/type checks, parsing, review, corruption handling and protected retrieval | PASS | API and browser checks covering malformed, unreadable, valid, stale-version and authorized document workflows |
| Candidate privacy and application uniqueness | PASS | Candidate session ownership, unpublished/closed job checks, duplicate applications, scoped staff reads and versioned resume access |
| Normalized email/phone duplicate handling | PASS | Unique email constraint and concurrent conflict test, candidate phone backfill and scoped potential duplicates |
| Advisory job matching and reproducibility | PASS | Required skills, experience, qualification, matching details, configurable weights, score range and 75% threshold. No recruitment transition is triggered by the advisory score. |
| Preferred-skills persistence | BLOCKED | Service accepts supplied preferred skills. Member 5 must approve and provide the job editor/persistence contract. |
| Talent pool | PASS | Existing directory extended with category, status, availability, skill and experience filters |
| Candidate Portal | PASS | Original and extended tests for registration, login, profile, published jobs, applications, status, notifications, interviews and assessment permissions |
| Backend API validation, transactions and migration | PASS for Member 6 | Validation, scoped queries, database uniqueness, migration-preservation tests and existing architecture. Shared baseline migration failures remain. |
| Member 1 automation | BLOCKED | Central event contract and transaction-delivery semantics pending. Integration points documented. |
| Member 5/7 staff document-to-application association | BLOCKED | Existing application resume IDs and entitled retrieval are documented; additional association requires the approved team contract. |
| Member 7 screening/interview handover | PASS | Candidate, job, application, stage, profile, documented resume and score API contracts available. Existing screening flow remains separate. |
| S3 cloud storage | PARTIAL | Mocked provider checks cover encryption, metadata, short-lived signed links, cache-control and unavailable storage. Real bucket/IAM/policy and object lifecycle reconciliation remain unverified. |
| OCR | LIMITATION | Scanned pages without text remain unreadable and eligible for manual review. No OCR service installed. |
| UI/UX and frontend build | PASS | Existing shared design system, role-aware navigation, responsive browser workflow, lint/build and actual browser smoke |
| Git and reporting | PASS | History reviewed, feature branch local, preserved stashes verified, required team contracts and test evidence documented |

The original numbered testing scenarios are covered as follows.

| Original scenario numbers | Verification |
|---|---|
| 1–2 registration/login and profile management | `test_verified_registration_claiming_recovery_and_role_boundaries`, `test_candidate_email_change_requires_same_signed_in_account`, candidate browser profile workflow |
| 3, 13, 21 directory filters, talent pool, pagination and totals | `test_directory_filtering_pagination_duplicates_matching_and_scopes` and browser candidate directory |
| 4–8 PDF/DOCX, invalid files, parsing and review | `test_staff_documents_parse_review_and_download`, `test_staff_upload_authentication_and_stream_limits`, `test_resume_parser_unreadable_and_invalid_xml`, `test_resume_parser_bounds_and_contact_evidence`, `test_portal_parsing_privacy_and_application_history` |
| 9 duplicates | Normalized, scoped phone indicators and concurrent email conflicts in directory tests |
| 10–12 matching, consistency and missing information | `test_matching_weights_missing_criteria_and_preferred_skills`, directory matching and browser score tests |
| 14–17 published-job visibility, applications, duplicate applications and status | `test_recruitment_workflow_and_document_versions`, `test_candidate_exam_and_closed_application_permissions`, `test_portal_parsing_privacy_and_application_history` |
| 18–20 unauthorized candidate and resume access, existing roles | Registration and role tests, `test_hiring_manager_sees_only_submitted_resumes_for_assigned_jobs`, private S3 mock and browser recruitment tests |
| 22 migration | `test_candidate_migration_preserves_and_indexes_existing_data` upgrades the baseline on SQLite and PostgreSQL with existing records |
| 23 frontend build | `npm run build` and Chromium against the built app |
| 24 existing backend regressions | Full SQLite/PostgreSQL suites and fresh unchanged baseline reproduction of inherited PostgreSQL failures |

## Security and dependency assessment

- The Member 6 API uses authenticated existing sessions, candidate ownership for portal routes, ATS writer checks for mutations and ATS read roles with hiring-manager job scope for records and documents. Tested attempts to retrieve unsubmitted or unrelated-job resumes and cross-candidate document IDs are denied. Local download responses use attachment disposition and no-store headers. Existing PDF preview is restricted by the response sandbox.
- The unchanged frontend lockfile contains Vite `8.3.6`, with one critical development-server advisory (`GHSA-p4f5-76q4-ffq7`, CVE-2026-140097). The affected condition is a network-exposed development server. Vite `8.3.7` addresses this version range. The production-dependency-only npm audit reports zero advisories. The current shared build dependency was not changed by Member 6. Member 11 should coordinate the patched Vite dependency before using network-exposed development servers or approving the merge. [GitHub advisory](https://github.com/advisories/GHSA-p4f5-76q4-ffq7)
- Python dependency audit checked 46 installed packages with 0 advisories and 0 skipped packages. This audit used a separate local audit-tool environment. The application dependency files are unchanged relative to main.
- The existing email unique index and the application candidate/job unique constraint prevent concurrent duplicate identities and applications. Phone duplicates are advisory because people may share a contact number. The migration only adds nullable metadata and an index, preserving candidate identity, linked accounts and applications.
- Staff uploads to S3 retain the existing server-side encryption and private, expiring download contract. Bucket public-access settings, IAM credentials and object cleanup after ambiguous database/provider failures require the approved S3 environment and team verification. The existing provider integration uses best-effort object cleanup if a metadata insert fails. No independent cloud or automation integration was introduced.

The original commits contain no private artifact paths or recognized credential patterns in added text, following inspection of all changed files and each commit. Generated test documents in test source are synthetic. Environment files, backup dumps, private resumes and the test database credentials remain local and ignored. The stash object IDs remained unchanged throughout review: `dffa8a6d55aa` and `e5d976766bb0` both still contain their original single-line `CrmStore.jsx` changes.

## Baseline PostgreSQL failures

The unchanged `960d011` commit was exported afresh and executed against disposable databases in the isolated loopback PostgreSQL cluster. The following six failures reproduced again:

- `test_uuid_migration_preserves_existing_records`
- `test_schema_organization_preserves_jobs_and_legacy_tables`
- `test_initial_migration_preserves_legacy_tables`
- `test_soft_delete_migration_preserves_existing_accounts`
- `test_email_reuse_migration_backfills_previously_deleted_accounts`
- `test_cin_migration_preserves_existing_registration`

The known causes are the UUID test inspecting the later company-verification event table before it exists and Alembic reporting the existing GSTIN expression-index metadata discrepancy. These are shared main-branch defects. The Member 6 migration follows the single current main revision `20261218_company_verification` with one resulting head, `20261221_candidate_resume`. It neither edits nor branches the other team migrations.

## Verification results

| Check | Passed | Failed | Result |
|---|---:|---:|---|
| All targeted Member 6 and Candidate Portal tests (SQLite) | 15 | 0 | PASS |
| All targeted Member 6 and Candidate Portal tests (PostgreSQL) | 15 | 0 | PASS |
| Full backend regression (SQLite) | 64 | 0 | PASS |
| Full backend regression (PostgreSQL) | 58 | 6 | FAIL — exact same six inherited checks as clean main |
| Six failing legacy PostgreSQL checks on clean baseline | 0 | 6 | FAIL — same inherited tests reproduced |
| Frontend lint and production build | 2 | 0 | PASS |
| Browser smoke workflows on isolated PostgreSQL and synthetic users | 2 | 0 | PASS |
| Installed Python dependency audit | 46 packages | 0 advisories | PASS |
| Production frontend dependency audit | — | 0 advisories | PASS |
| Complete frontend dependency audit | — | 1 critical inherited advisory | FAIL — Vite development dependency |
| Local development app readiness, API health and candidate page | 3 | 0 | PASS — existing migration head, connected local DB, HTTP 200 |

The full PostgreSQL run failed on exactly the same named six tests as the unchanged baseline. The targeted PostgreSQL migration and document-preservation checks passed. The build retains the existing chunk-size warning, and the backend suite retains the framework deprecation and original SQLite expression-index reflection warnings. All test data was synthetic and isolated. The isolated PostgreSQL test service was stopped after testing. The locally running development application was refreshed using its existing database and migration head.

## PASS/FAIL checklist

| Requested review check | Verdict |
|---|---|
| 1. Review all original 23 files and 3 local commits | PASS |
| 2. Compare to latest GitHub main | PASS — exact ancestor confirmed |
| 3. Verify original Member 6 work allocation | PASS for independent scope; team dependencies identified |
| 4. Security, permissions, data integrity and regressions | PASS for reviewed Member 6 changes; FAIL for inherited Vite advisory and legacy PostgreSQL checks |
| 5. Candidate privacy, downloads, duplicates and matching | PASS — expanded tests |
| 6. Reconfirm the six PostgreSQL failures on unchanged baseline | PASS — all six reproduced |
| 7. Run all targeted tests and frontend production build again | PASS — both engines, lint, build and browser checks |
| 8. Preserve Git stashes | PASS — original object IDs intact |
| 9. Check commits for credentials and private artifacts | PASS — original history and review diff scanned |
| 10. Migration compatibility with current main | PASS for Member 6 — single descendant head and preserved records; shared migration regressions remain |
| 11. Document Members 1, 5 and S3 pending integration | PASS |
| 12. Correct assignment-specific review defects | PASS — local security hardening, version guards and expanded verification |

## Merge gates and verdict

- The branch may be pushed and a pull request opened for peer review after approval. The source-level Member 6 changes and tests are independently reviewable.
- Final merge should wait for resolution or explicit team disposition of the six inherited PostgreSQL migration failures and the inherited critical Vite development dependency advisory.
- The relevant team owners must approve the Member 1 event contract, Member 5 preferred-skill/job association contracts and actual S3 infrastructure checks before those dependent features can be marked completed.
