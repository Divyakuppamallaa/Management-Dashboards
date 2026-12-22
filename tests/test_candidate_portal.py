from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from backend import schema as t
from backend.candidate_documents import DOCX, PDF
from backend.outbound_mail import deliver_pending
from test_platform import PASSWORD, database, expect, login, platform


CANDIDATE = "/api/candidate"


def capture_links(monkeypatch):
    mailed = []

    def capture(_settings, email, token, **options):
        mailed.append((email, token, options))

    monkeypatch.setattr("backend.candidate_api.send_link", capture)
    monkeypatch.setattr("backend.auth.send_link", capture)
    return mailed


def verified_candidate(client, mailed, email):
    expect(client.post(f"{CANDIDATE}/register", json={"name": "Portal Candidate", "email": email}), 202)
    expect(client.post("/api/auth/register", json={"token": mailed[-1][1], "password": PASSWORD}), 204)
    account = expect(client.post("/api/auth/login", json={"email": email, "password": PASSWORD}), 200)
    assert account["role"] == "CANDIDATE"
    return account


def make_resume(label):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                         '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         f'<w:body><w:p><w:r><w:t>{label}</w:t></w:r></w:p></w:body></w:document>')
    return stream.getvalue()


def upload(client, filename, content, media=DOCX):
    return client.post(f"{CANDIDATE}/resume", params={"filename": filename}, content=content, headers={"Content-Type": media})


def test_verified_registration_claiming_recovery_and_role_boundaries(platform, monkeypatch):
    app, staff, members = platform
    mailed = capture_links(monkeypatch)
    login(staff, members["ADMIN"])
    email = "existing-candidate@example.com"
    existing = expect(staff.post("/api/ats/candidates/", json={"name": "Existing profile", "email": email, "notes": "Private"}), 201)
    expect(staff.get(f"{CANDIDATE}/profile"), 403)
    registration = {"name": "Qualified candidate", "email": email}
    with TestClient(app) as client:
        response = expect(client.post(f"{CANDIDATE}/register", json=registration), 202)
        assert response == expect(client.post(f"{CANDIDATE}/register", json=registration), 202)
        assert len(mailed) == 1
        initial = mailed[0][1]
        assert expect(staff.get(f"/api/ats/candidates/{existing['id']}"), 200)["userId"] is None
        expect(client.get(f"{CANDIDATE}/profile"), 401)
        expect(client.post("/api/auth/login", json={"email": email, "password": PASSWORD}), 401)
        with app.state.engine.begin() as db:
            db.execute(update(t.reset_tokens).values(expiresAt=datetime.now(UTC) - timedelta(seconds=1)))
        expect(client.post("/api/auth/register", json={"token": initial, "password": PASSWORD}), 400)
        expect(client.post(f"{CANDIDATE}/register/resend", json={"email": email}), 202)
        token = mailed[-1][1]
        expect(client.post("/api/auth/register", json={"token": token + "invalid", "password": PASSWORD}), 400)
        expect(client.post("/api/auth/register", json={"token": token, "password": PASSWORD}), 204)
        expect(client.post("/api/auth/register", json={"token": token, "password": PASSWORD}), 400)
        assert response == expect(client.post(f"{CANDIDATE}/register", json=registration), 202)
        assert response == expect(client.post(f"{CANDIDATE}/register/resend", json={"email": email}), 202)
        expect(client.post(f"{CANDIDATE}/register", json=registration), 429)
        assert len(mailed) == 2
        account = expect(client.post("/api/auth/login", json={"email": email, "password": PASSWORD}), 200)
        assert expect(client.get(f"{CANDIDATE}/profile"), 200)["id"] == existing["id"]
        assert "notes" not in expect(client.get(f"{CANDIDATE}/profile"), 200)
        expect(client.get("/api/ats/jobs/"), 403)
        expect(client.get("/api/ats/notifications"), 403)
        expect(client.get("/api/companies/"), 403)
        expect(client.get("/api/users"), 403)
        expect(staff.put(f"/api/users/{account['id']}", json={"role": "ADMIN", "active": True}), 403)
        expect(staff.put(f"/api/ats/candidates/{existing['id']}", json={"email": "wrong@example.com"}), 409)
        expect(client.put(f"{CANDIDATE}/profile", json={"name": "Bad update", "role": "ADMIN"}), 422)
        expect(client.put(f"{CANDIDATE}/profile", json={"name": "Verified Candidate", "phone": "555-1234", "qualification": "BSc"}), 200)
        saved = expect(staff.get(f"/api/ats/candidates/{existing['id']}"), 200)
        assert saved["name"] == "Verified Candidate" and saved["notes"] == "Private"
        assert saved["qualification"] == "BSc" and saved["userId"] == account["id"]
        expect(client.post("/api/auth/forgot-password", json={"email": email}), 202)
        recovery = mailed[-1][1]
        new_password = "candidate recovery test password"
        expect(client.post("/api/auth/reset-password", json={"token": recovery, "password": new_password}), 204)
        expect(client.get(f"{CANDIDATE}/profile"), 401)
        expect(client.post("/api/auth/login", json={"email": email, "password": new_password}), 200)
        expect(staff.put(f"/api/users/{account['id']}", json={"role": "CANDIDATE", "active": False}), 200)
        expect(client.get(f"{CANDIDATE}/profile"), 401)
        expect(client.post("/api/auth/login", json={"email": email, "password": new_password}), 401)


def test_recruitment_workflow_and_document_versions(platform, monkeypatch):
    app, staff, members = platform
    mailed = capture_links(monkeypatch)
    login(staff, members["ADMIN"])
    company = expect(staff.post("/api/companies/", json={"name": "Portal company"}), 201)
    login(staff, members["RECRUITER"])

    def create_job(name, **fields):
        return expect(staff.post("/api/ats/jobs/", json={"name": name, "companyId": company["id"],
            "description": "Help build recruitment software", "location": "Hyderabad", "employment": "Full-time",
            "experienceMin": "1.5", "experienceMax": "4", "notes": "Internal budget only", **fields}), 201)["id"]

    job = create_job("Portal Engineer", status="Active")
    unpublished = create_job("Unpublished Engineer", status="Active")
    private = create_job("Internal Engineer", status="Active", internalOnly=True)
    expired = create_job("Expired Engineer", status="Active", deadline="2000-01-01")
    closed = create_job("Closed Engineer", status="Closed")
    draft = create_job("Draft Engineer", status="Draft")

    def publish(job_id, value=True):
        return staff.put(f"/api/ats/jobs/{job_id}/publication", json={"published": value})

    for hidden in (private, expired, closed, draft):
        expect(publish(hidden), 409)
    expect(publish(job), 200)
    document = make_resume("Original resume")
    replacement = make_resume("Replacement resume")
    with TestClient(app) as candidate, TestClient(app) as other:
        public = expect(candidate.get(f"{CANDIDATE}/jobs?q=engineer&location=hyd&employment=Full-time&experience=2"), 200)
        assert [item["id"] for item in public["items"]] == [job]
        assert "notes" not in expect(candidate.get(f"{CANDIDATE}/jobs/{job}"), 200)
        assert expect(candidate.get(f"{CANDIDATE}/jobs?experience=5"), 200)["total"] == 0
        for hidden in (private, expired, closed, draft, unpublished):
            expect(candidate.get(f"{CANDIDATE}/jobs/{hidden}"), 404)
        expect(candidate.get(f"{CANDIDATE}/resume/download"), 401)
        account = verified_candidate(candidate, mailed, "applicant@example.com")
        verified_candidate(other, mailed, "other-applicant@example.com")
        expect(candidate.put(f"/api/ats/jobs/{job}/publication", json={"published": False}), 403)
        expect(upload(candidate, "unsafe.exe", b"test"), 415)
        expect(upload(candidate, "../resume.docx", document), 422)
        expect(upload(candidate, "wrong.pdf", document, PDF), 422)
        expect(upload(candidate, "large.pdf", b"x" * (app.state.settings.resume_max_bytes + 1), PDF), 413)
        resume = expect(upload(candidate, "resume.docx", document), 201)
        assert candidate.get(f"{CANDIDATE}/resume/download").content == document
        payload = {"jobId": job, "resumeId": resume["id"], "coverLetter": "My cover letter", "consent": True}
        expect(candidate.post(f"{CANDIDATE}/applications", json={**payload, "consent": False}), 422)
        expect(other.post(f"{CANDIDATE}/applications", json=payload), 422)
        expect(candidate.post(f"{CANDIDATE}/applications", json={**payload, "jobId": unpublished}), 409)

        def apply(_):
            return candidate.post(f"{CANDIDATE}/applications", json=payload)

        with ThreadPoolExecutor(max_workers=2) as workers:
            answers = list(workers.map(apply, range(2)))
        assert sorted(reply.status_code for reply in answers) == [201, 409]
        application = next(reply.json() for reply in answers if reply.status_code == 201)
        assert application["stage"] == "Applied" and application["source"] == "Candidate Portal"
        app_id = application["id"]
        route = f"{CANDIDATE}/applications/{app_id}"
        ats = f"/api/ats/applications/{app_id}"
        assert expect(staff.get(ats), 200)["resumeId"] == resume["id"]
        assert staff.get(f"{ats}/resume").content == document
        expect(other.get(route), 404)
        expect(other.get(f"{route}/resume"), 404)
        expect(other.get(f"{route}/history"), 404)
        expect(candidate.put(f"{ats}/stage", json={"stage": "Hired"}), 403)
        expect(staff.put(ats, json={"notes": "Confidential screening notes"}), 200)
        assert "notes" not in expect(candidate.get(route), 200)
        expect(upload(candidate, "replacement.docx", replacement), 201)
        assert candidate.get(f"{CANDIDATE}/resume/download").content == replacement
        expect(candidate.delete(f"{CANDIDATE}/resume"), 204)
        assert candidate.get(f"{route}/resume").content == document
        assert staff.get(f"{ats}/resume").content == document

        for stage in ("Screening", "Interview"):
            expect(staff.put(f"{ats}/stage", json={"stage": stage}), 200)
            assert expect(candidate.get(route), 200)["stage"] == stage
        dt = datetime.now(UTC) + timedelta(days=2)
        interview = expect(staff.post("/api/ats/interviews/", json={"applicationId": app_id,
            "interviewerId": members["RECRUITER"]["id"], "startsAt": dt.isoformat(), "endsAt": (dt + timedelta(hours=1)).isoformat(),
            "mode": "Video", "interviewType": "Technical", "location": "https://example.com/meeting", "notes": "Private agenda",
            "feedback": "Private feedback", "candidateInstructions": "Bring an example of your work"}), 201)
        visible = expect(candidate.get(f"{CANDIDATE}/interviews"), 200)["items"][0]
        assert visible["candidateInstructions"] == "Bring an example of your work" and visible["interviewType"] == "Technical"
        assert "notes" not in visible and "feedback" not in visible
        assert expect(other.get(f"{CANDIDATE}/interviews?application={app_id}"), 200)["total"] == 0
        interview_path = f"/api/ats/interviews/{interview['id']}"
        moved = {"startsAt": (dt + timedelta(days=1)).isoformat(), "endsAt": (dt + timedelta(days=1, hours=1)).isoformat()}
        expect(staff.put(interview_path, json=moved), 200)
        expect(staff.put(interview_path, json=moved), 200)
        expect(staff.put(interview_path, json={"status": "Cancelled"}), 200)
        assert expect(candidate.get(f"{CANDIDATE}/interviews"), 200)["items"][0]["status"] == "Cancelled"
        expect(publish(job, False), 200)
        expect(candidate.get(f"{CANDIDATE}/jobs/{job}"), 404)
        assert expect(candidate.get(f"{CANDIDATE}/applications"), 200)["total"] == 1
        for stage in ("Offer", "Hired"):
            expect(staff.put(f"{ats}/stage", json={"stage": stage}), 200)
        assert [item["stage"] for item in expect(candidate.get(f"{route}/history"), 200)["items"]] == ["Applied", "Screening", "Interview", "Offer", "Hired"]
        assert expect(candidate.get(f"{route}/history?page=2&limit=1"), 200)["items"][0]["stage"] == "Screening"
        notices = expect(candidate.get(f"{CANDIDATE}/notifications"), 200)
        assert any("Offer" in item["message"] for item in notices["items"])
        notice_id = notices["items"][0]["id"]
        expect(other.post(f"{CANDIDATE}/notifications/{notice_id}/read"), 404)
        expect(candidate.post(f"{CANDIDATE}/notifications/{notice_id}/read"), 204)
        expect(candidate.post(f"{CANDIDATE}/notifications/read-all"), 204)
        assert expect(candidate.get(f"{CANDIDATE}/notifications"), 200)["unread"] == 0
        assert expect(candidate.get(f"{CANDIDATE}/dashboard"), 200)["applications"] == 1

    sent = []
    with app.state.engine.connect() as db:
        assert db.scalar(select(func.count()).select_from(t.candidate_mail).where(t.candidate_mail.c.userId == account["id"])) == 4
    monkeypatch.setattr("backend.outbound_mail.send_message", lambda *args, **kwargs: False)
    assert deliver_pending(app.state.engine, app.state.settings)
    with app.state.engine.begin() as db:
        db.execute(update(t.candidate_mail).values(retryAt=datetime.now(UTC)))
    monkeypatch.setattr("backend.outbound_mail.send_message", lambda *args, **kwargs: sent.append(kwargs["message_id"]) or True)
    for _ in range(4):
        assert deliver_pending(app.state.engine, app.state.settings)
    assert len(set(sent)) == 4 and not deliver_pending(app.state.engine, app.state.settings)


def test_candidate_email_change_requires_same_signed_in_account(platform, monkeypatch):
    app, staff, members = platform
    mailed = capture_links(monkeypatch)
    verification = []
    monkeypatch.setattr("backend.candidate_api.send_message", lambda *args: verification.append(args[-1].split("#email-token=")[1].split()[0]))
    with TestClient(app) as first, TestClient(app) as second:
        original = verified_candidate(first, mailed, "first@example.com")
        verified_candidate(second, mailed, "second@example.com")
        expect(first.post(f"{CANDIDATE}/email", json={"email": "verified@example.com"}), 202)
        assert expect(first.get(f"{CANDIDATE}/profile"), 200)["email"] == original["email"]
        body = {"token": verification[0]}
        expect(second.post(f"{CANDIDATE}/email/confirm", json=body), 400)
        assert expect(first.post(f"{CANDIDATE}/email/confirm", json=body), 200)["email"] == "verified@example.com"
        expect(first.post(f"{CANDIDATE}/email/confirm", json=body), 400)
        expect(first.post("/api/auth/login", json={"email": original["email"], "password": PASSWORD}), 401)
        assert expect(first.post("/api/auth/login", json={"email": "verified@example.com", "password": PASSWORD}), 200)["id"] == original["id"]
        profile_id = expect(first.get(f"{CANDIDATE}/profile"), 200)["id"]
        login(staff, members["ADMIN"])
        expect(staff.delete(f"/api/users/{original['id']}"), 204)
        expect(first.get(f"{CANDIDATE}/profile"), 401)
        restored = verified_candidate(second, mailed, "verified@example.com")
        assert restored["id"] != original["id"]
        assert expect(second.get(f"{CANDIDATE}/profile"), 200)["id"] == profile_id

def test_candidate_exam_and_closed_application_permissions(
    platform, monkeypatch
):
    from uuid import uuid4
    from sqlalchemy import insert

    app, staff, members = platform
    mailed = capture_links(monkeypatch)

    login(staff, members["ADMIN"])

    company = expect(
        staff.post(
            "/api/companies/",
            json={"name": "Candidate V2 Test Company"},
        ),
        201,
    )

    login(staff, members["RECRUITER"])

    job = expect(
        staff.post(
            "/api/ats/jobs/",
            json={
                "name": "Candidate V2 Test Engineer",
                "companyId": company["id"],
                "description": "Synthetic recruitment test",
                "location": "Hyderabad",
                "employment": "Full-time",
                "status": "Active",
            },
        ),
        201,
    )["id"]

    expect(
        staff.put(
            f"/api/ats/jobs/{job}/publication",
            json={"published": True},
        ),
        200,
    )

    with TestClient(app) as candidate, TestClient(app) as other:

        # 1. Create two independent candidate accounts.

        verified_candidate(
            candidate, mailed, "candidate-v2@example.com"
        )

        verified_candidate(
            other, mailed, "other-v2@example.com"
        )

        assert expect(
            other.get(f"{CANDIDATE}/applications"), 200
        )["total"] == 0

        resume = expect(
            upload(
                candidate,
                "resume.docx",
                make_resume("Synthetic test resume"),
            ),
            201,
        )

        application = expect(
            candidate.post(
                f"{CANDIDATE}/applications",
                json={
                    "jobId": job,
                    "resumeId": resume["id"],
                    "coverLetter": "Test application",
                    "consent": True,
                },
            ),
            201,
        )

        app_id = application["id"]

        route = f"{CANDIDATE}/applications/{app_id}"
        exam = f"{route}/exam"
        ats = f"/api/ats/applications/{app_id}"

        # 2. Verify application ownership and invalid IDs.

        assert expect(candidate.get(route), 200)["id"] == app_id

        expect(other.get(route), 404)
        expect(other.get(f"{route}/history"), 404)

        expect(
            candidate.get(f"{CANDIDATE}/applications/invalid-id"),
            422,
        )

        expect(staff.get(route), 403)

        with TestClient(app) as anonymous:
            expect(anonymous.get(route), 401)

        # 3. Verify missing exam invitation.

        expect(candidate.get(exam), 404)
        expect(other.get(exam), 404)

        expect(
            staff.put(ats + "/stage", json={"stage": "Screening"}),
            200,
        )

        # 4. Create synthetic exam records in the test database.

        stamp = datetime.now(UTC)

        plan = {
            "criteria": [],
            "minutes": 30,
            "version": 1,
            "published": True,
            "questions": [
                {
                    "prompt": "Which language is used by FastAPI?",
                    "options": ["Python", "Java"],
                    "correct": 0,
                }
            ],
        }

        expired_state = {
            "invitedUntil": (
                stamp - timedelta(days=1)
            ).isoformat(),
            "answers": {},
        }

        attempt_id = str(uuid4())

        with app.state.engine.begin() as db:
            db.execute(
                insert(t.screening_plans).values(
                    id=str(uuid4()),
                    jobId=job,
                    content=plan,
                )
            )

            db.execute(
                insert(t.screening_attempts).values(
                    id=attempt_id,
                    applicationId=app_id,
                    content=expired_state,
                )
            )

        def set_exam_state(state):
            with app.state.engine.begin() as db:
                db.execute(
                    update(t.screening_attempts)
                    .where(t.screening_attempts.c.id == attempt_id)
                    .values(content=state)
                )

        def read_exam_state():
            with app.state.engine.connect() as db:
                return db.scalar(
                    select(t.screening_attempts.c.content)
                    .where(t.screening_attempts.c.id == attempt_id)
                )

        # 5. Verify exam ownership and expired invitations.

        expect(candidate.get(exam), 200)
        expect(other.get(exam), 404)

        expect(
            other.post(exam + "/start", json={"accepted": True}),
            404,
        )

        expect(
            candidate.post(
                exam + "/start",
                json={"accepted": True},
            ),
            410,
        )

        assert read_exam_state() == expired_state

        # 6. Verify normal exam start and answer submission.

        valid_state = {
            "invitedUntil": (
                stamp + timedelta(days=1)
            ).isoformat(),
            "answers": {},
        }

        set_exam_state(valid_state)

        started = expect(
            candidate.post(
                exam + "/start",
                json={"accepted": True},
            ),
            200,
        )

        assert started["deadline"]
        assert started["submitted"] is False
        assert len(started["questions"]) == 1
        assert "correct" not in started["questions"][0]

        expect(
            candidate.put(
                exam + "/answers",
                json={"answers": {"0": 99}},
            ),
            422,
        )

        expect(
            other.put(
                exam + "/answers",
                json={"answers": {"0": 1}},
            ),
            404,
        )

        saved = expect(
            candidate.put(
                exam + "/answers",
                json={"answers": {"0": 0}},
            ),
            200,
        )

        assert saved["submitted"] is False
        assert read_exam_state()["answers"] == {"0": 0}

        submitted = expect(
            candidate.post(
                exam + "/submit",
                json={"answers": {"0": 0}},
            ),
            200,
        )

        assert submitted["submitted"] is True
        assert read_exam_state()["submittedAt"]

        # 7. Verify expired exam answer protection.

        expired_attempt = {
            **valid_state,
            "deadline": (
                stamp - timedelta(minutes=1)
            ).isoformat(),
            "answers": {"0": 0},
        }

        set_exam_state(expired_attempt)

        expired_view = expect(candidate.get(exam), 200)

        assert expired_view["submitted"] is True
        assert expired_view["questions"] == []

        response = expect(
            candidate.put(
                exam + "/answers",
                json={"answers": {"0": 1}},
            ),
            200,
        )

        assert response["submitted"] is True
        assert read_exam_state() == expired_attempt

        # 8. Create a future interview.

        expect(
            staff.put(
                ats + "/stage",
                json={"stage": "Interview"},
            ),
            200,
        )

        dt = datetime.now(UTC) + timedelta(days=2)

        interview = expect(
            staff.post(
                "/api/ats/interviews/",
                json={
                    "applicationId": app_id,
                    "interviewerId": members["RECRUITER"]["id"],
                    "startsAt": dt.isoformat(),
                    "endsAt": (
                        dt + timedelta(hours=1)
                    ).isoformat(),
                    "mode": "Video",
                    "interviewType": "Technical",
                    "location": "https://example.com/meeting",
                    "allowCandidateChanges": True,
                },
            ),
            201,
        )

        interview_id = interview["id"]

        interview_route = (
            f"{CANDIDATE}/interviews/{interview_id}"
        )

        own_interviews = expect(
            candidate.get(
                f"{CANDIDATE}/interviews?application={app_id}"
            ),
            200,
        )

        assert own_interviews["total"] == 1
        assert own_interviews["items"][0]["id"] == interview_id

        assert expect(
            other.get(
                f"{CANDIDATE}/interviews?application={app_id}"
            ),
            200,
        )["total"] == 0

        expect(
            other.post(interview_route + "/cancel"),
            404,
        )

        expect(
            other.post(interview_route + "/request-reschedule"),
            404,
        )

        # 9. Verify normal interview reschedule request.

        expect(
            candidate.post(
                interview_route + "/request-reschedule"
            ),
            204,
        )

        # 10. Verify all closed application stages.

        active_attempt = {
            **valid_state,
            "deadline": (
                stamp + timedelta(minutes=30)
            ).isoformat(),
            "answers": {"0": 0},
        }

        set_exam_state(active_attempt)

        for stage in ("Hired", "Rejected", "Withdrawn"):

            # Seed the closed state directly to isolate
            # candidate permissions from staff transition rules.

            with app.state.engine.begin() as db:
                db.execute(
                    update(t.applications)
                    .where(t.applications.c.id == app_id)
                    .values(stage=stage)
                )

            # Historical information remains accessible.

            assert expect(
                candidate.get(route), 200
            )["stage"] == stage

            expect(candidate.get(exam), 200)
            expect(candidate.get(f"{route}/history"), 200)

            expect(
                candidate.get(
                    f"{CANDIDATE}/interviews?application={app_id}"
                ),
                200,
            )

            # Closed applications cannot start or modify exams.

            expect(
                candidate.post(
                    exam + "/start",
                    json={"accepted": True},
                ),
                409,
            )

            expect(
                candidate.put(
                    exam + "/answers",
                    json={"answers": {"0": 1}},
                ),
                409,
            )

            expect(
                candidate.post(
                    exam + "/submit",
                    json={"answers": {"0": 1}},
                ),
                409,
            )

            assert read_exam_state() == active_attempt

            # Closed applications cannot modify interviews.

            expect(
                candidate.post(interview_route + "/cancel"),
                409,
            )

            expect(
                candidate.post(
                    interview_route + "/request-reschedule"
                ),
                409,
            )

            expect(other.get(route), 404)
            expect(other.get(exam), 404)

        final_interview = expect(
            candidate.get(
                f"{CANDIDATE}/interviews?application={app_id}"
            ),
            200,
        )["items"][0]

        assert final_interview["status"] == "Scheduled"