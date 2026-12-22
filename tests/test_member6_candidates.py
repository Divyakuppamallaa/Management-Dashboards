from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from alembic import command
from alembic.config import Config
from botocore.exceptions import NoCredentialsError
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, Table, select
from pypdf import PdfWriter

from backend import schema as t
from backend.candidate_matching import candidate_match
from backend.db import build_engine
from backend.resume_parser import DOCX, PDF, extract_information, parse_resume
from test_candidate_portal import capture_links, make_resume, upload, verified_candidate
from test_platform import ROOT, database, expect, login, platform


ATS = "/api/ats/candidates"
PORTAL = "/api/candidate"


def pdf_resume():
    contents = b"BT /F1 11 Tf 12 TL 15 250 Td (Jane Example) Tj T* (jane@example.com) Tj T* (Skills: Python, SQL) Tj T* (Education: BSc) Tj T* (Experience: 4 years) Tj ET"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length " + str(len(contents)).encode() + b" >>\nstream\n" + contents + b"\nendstream"]
    result = b"%PDF-1.4\n"
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(result)
    return (result + f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode() +
            b"".join(f"{offset:010} 00000 n \n".encode() for offset in offsets[1:]) +
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())


def test_directory_filtering_pagination_duplicates_matching_and_scopes(platform):
    app, staff, members = platform
    login(staff, members["ADMIN"])
    company = expect(staff.post("/api/companies/", json={"name": "Sample Client"}), 201)
    job = expect(staff.post("/api/ats/jobs/", json={"name": "Engineer", "companyId": company["id"], "status": "Active",
        "skills": "Python, SQL", "experienceMin": 3, "qualification": "BSc", "managerId": members["HIRING_MANAGER"]["id"]}), 201)
    unrelated_job = expect(staff.post("/api/ats/jobs/", json={"name": "Other job", "companyId": company["id"]}), 201)
    login(staff, members["RECRUITER"])
    first = expect(staff.post(ATS + "/", json={"name": "Alex Example", "email": "alex@example.com", "phone": "+1 (555) 123-4567",
        "skills": "Python, SQL", "experience": 4, "qualification": "BSc", "availability": "Available", "talentCategory": "Engineering"}), 201)
    second = expect(staff.post(ATS + "/", json={"name": "Blair Example", "email": "blair@example.com", "phone": "0015551234567",
        "skills": "Python", "experience": 1, "candidateStatus": "On hold", "talentCategory": "Engineering"}), 201)
    third = expect(staff.post(ATS + "/", json={"name": "Casey Example", "skills": "Sales"}), 201)

    expect(staff.post(ATS + "/", json={"name": "Duplicate", "email": "ALEX@example.com"}), 409)
    def duplicate_submission(_):
        return staff.post(ATS + "/", json={"name": "Concurrent", "email": "concurrent@example.com"}).status_code
    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(duplicate_submission, range(2))) == [201, 409]

    result = expect(staff.get(ATS + "/", params={"category": "engineering", "limit": 1, "sort": "name"}), 200)
    assert result["total"] == 2 and result["items"][0]["id"] == first["id"]
    assert result["items"][0]["potentialDuplicates"] == 1
    assert expect(staff.get(ATS + "/", params={"category": "engineering", "limit": 1, "page": 2, "sort": "name"}), 200)["items"][0]["id"] == second["id"]
    filtered = expect(staff.get(ATS + "/", params={"q": "alex", "skill": "PYTHON", "min_experience": 3,
                       "max_experience": 5, "availability": "Available", "status": "Active"}), 200)
    assert [item["id"] for item in filtered["items"]] == [first["id"]]
    assert expect(staff.get(ATS + "/?status=On%20hold"), 200)["total"] == 1
    expect(staff.get(ATS + "/?min_experience=8&max_experience=3"), 422)
    assert expect(staff.get(f"{ATS}/{first['id']}/duplicates"), 200)[0]["id"] == second["id"]

    application = expect(staff.post("/api/ats/applications", json={"candidateId": first["id"], "jobId": job["id"]}), 201)
    result = expect(staff.get(ATS + "/", params={"job_id": job["id"]}), 200)
    assert result["total"] == 1 and result["items"][0]["match"]["score"] == 100
    result = expect(staff.get(ATS + "/", params={"job_id": job["id"], "include_pool": True}), 200)
    assert result["total"] == 4
    match_path = f"{ATS}/{first['id']}/match/{job['id']}"
    assert expect(staff.get(match_path), 200) == expect(staff.get(match_path), 200)
    assert expect(staff.get(f"{ATS}/{third['id']}/match/{job['id']}"), 200)["score"] == 0
    assert expect(staff.get(f"{ATS}/{first['id']}/match/{unrelated_job['id']}"), 200)["score"] is None
    updated = expect(staff.put(f"{ATS}/{first['id']}", json={"name": "Alex Updated", "educationDetails": "BSc in 2020",
                     "workExperience": "Software development", "summary": "Candidate summary"}), 200)
    assert updated["workExperience"] == "Software development"
    history = expect(staff.get("/api/ats/applications", params={"candidate_id": first["id"], "limit": 1}), 200)
    assert history["total"] == 1 and history["items"][0]["id"] == application["id"] and history["items"][0]["name"] == "Alex Updated"
    login(staff, members["HIRING_MANAGER"])
    assert expect(staff.get(ATS + "/"), 200)["total"] == 1
    assert expect(staff.get(f"{ATS}/{first['id']}/duplicates"), 200) == []
    expect(staff.get(f"{ATS}/{first['id']}/match/{unrelated_job['id']}"), 404)
    expect(staff.get(f"{ATS}/{second['id']}"), 404)
    expect(staff.put(f"{ATS}/{first['id']}", json={"skills": "Changed"}), 403)
    login(staff, members["CRM_USER"])
    expect(staff.get(ATS + "/"), 403)


def test_matching_weights_missing_criteria_and_preferred_skills():
    candidate = {"id": "candidate", "skills": "Python, JavaScript", "experience": 2, "qualification": "BSc"}
    job = {"id": "job", "skills": "Python, Java", "preferredSkills": "JavaScript, Python", "experienceMin": 4, "qualification": "BSc"}
    match = candidate_match(candidate, job)
    assert match.score == 62.5
    assert match.missingSkills == ["Java"] and match.matchedPreferredSkills == ["JavaScript"]
    assert candidate_match(candidate, job, (20, 50, 20, 10)).score == 80
    assert candidate_match({"id": "candidate"}, job).score == 0
    assert candidate_match({"id": "candidate", "experience": ""}, job).score == 0
    assert candidate_match(candidate, {"id": "job"}).meetsThreshold is None
    threshold = candidate_match({"id": "candidate", "skills": " Python, SQL; C, Python"},
                                {"id": "job", "skills": "Python, SQL, Java, C"})
    assert threshold.score == 75 and threshold.meetsThreshold is True
    assert threshold.missingSkills == ["Java"]


def test_resume_parser_unreadable_and_invalid_xml():
    writer = PdfWriter()
    writer.add_blank_page(300, 300)
    stream = BytesIO()
    writer.write(stream)
    assert parse_resume(stream.getvalue(), PDF)["status"] == "Unreadable"
    assert parse_resume(make_resume("<unclosed-tag>"), DOCX)["status"] == "Failed"
    assert parse_resume(b"legacy", "application/msword")["status"] == "Unsupported"


def test_resume_parser_bounds_and_contact_evidence():
    assert extract_information("a" * 100_000).email is None
    details = extract_information("Example Person\nExperience: 2018-2022\nPhone: +1 (555) 123-4567\nEmail: test@example.com")
    assert details.phone == "+1 (555) 123-4567" and details.email == "test@example.com"
    assert extract_information("Example Person\nExperience: 2018-2022").phone is None
    # The declaration is also prohibited when the Word XML is UTF-16 encoded.
    output = BytesIO()
    with ZipFile(BytesIO(make_resume("Original"))) as template, ZipFile(output, "w") as archive:
        for name in template.namelist():
            content = template.read(name)
            if name == "word/document.xml":
                markup = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE w:document [<!ENTITY test "Example">]>' + content.decode().replace("Original", "&test;")
                content = markup.encode("utf-16")
            archive.writestr(name, content)
    malicious = output.getvalue()
    assert parse_resume(malicious, DOCX)["status"] == "Failed"


def test_staff_documents_parse_review_and_download(platform):
    _, staff, members = platform
    login(staff, members["RECRUITER"])
    candidate = expect(staff.post(ATS + "/", json={"name": "Jane Example"}), 201)
    path = f"{ATS}/{candidate['id']}/documents"
    def send(filename, content, media):
        return staff.post(path, files={"file": (filename, content, media)})
    pdf = pdf_resume()
    parsed = expect(send("example.pdf", pdf, PDF), 201)
    info = parsed["parseResult"]["extracted"]
    assert parsed["parseResult"]["status"] == "Parsed" and info["name"] == "Jane Example"
    assert info["email"] == "jane@example.com" and info["skills"] == ["Python", "SQL"]
    assert info["education"] == "BSc" and info["yearsExperience"] == "4"
    docx = make_resume("Name: Jane Example\nSkills: Python, Excel\nEducation: BSc\nWork experience: 3 years")
    doc = expect(send("example.docx", docx, DOCX), 201)
    assert doc["parseResult"]["extracted"]["skills"] == ["Python", "Excel"]
    expect(send("invalid.pdf", b"invalid", PDF), 422)
    expect(send("invalid.docx", b"PK\x03\x04", DOCX), 422)
    expect(send("invalid.exe", b"test", "application/octet-stream"), 415)
    failed = expect(send("damaged.pdf", b"%PDF-1.4\ninvalid\n%%EOF", PDF), 201)
    assert failed["parseResult"]["status"] == "Failed"
    reviewed = expect(staff.put(f"{path}/{parsed['id']}/extraction", json={"name": "Jane Corrected", "skills": ["Python"]}), 200)
    assert reviewed["extracted"]["name"] == "Jane Example" and reviewed["reviewed"]["name"] == "Jane Corrected"
    assert expect(staff.post(f"{path}/{parsed['id']}/parse"), 200)["reviewed"]["name"] == "Jane Corrected"
    assert staff.get(f"{path}/{parsed['id']}/download").content == pdf
    assert len(expect(staff.get(path), 200)) == 3
    different = expect(staff.post(ATS + "/", json={"name": "Different candidate"}), 201)
    expect(staff.get(f"{ATS}/{different['id']}/documents/{parsed['id']}/download"), 404)
    assert expect(staff.get(ATS + "/?has_resume=true"), 200)["total"] == 1
    login(staff, members["HIRING_MANAGER"])
    expect(staff.get(f"{path}/{parsed['id']}/download"), 404)
    expect(staff.put(f"{path}/{parsed['id']}/extraction", json={"name": "Bad"}), 403)
    login(staff, members["CRM_USER"])
    expect(staff.get(path), 403)


def test_staff_upload_authentication_and_stream_limits(platform, monkeypatch):
    app, staff, members = platform
    login(staff, members["RECRUITER"])
    candidate = expect(staff.post(ATS + "/", json={"name": "Upload Limit"}), 201)
    path = f"{ATS}/{candidate['id']}/documents"
    monkeypatch.setattr("backend.document_api.MAX_FILE_SIZE", 1024)
    monkeypatch.setattr("backend.document_api.MAX_MULTIPART_SIZE", 2048)
    boundary = "member6-test"
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    def streamed():
        yield f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="large.pdf"\r\n\r\n'.encode()
        yield b"x" * 2500
        yield f"\r\n--{boundary}--\r\n".encode()
    with TestClient(app) as anonymous:
        expect(anonymous.post(path, content=streamed(), headers=headers), 401)
    expect(staff.post(path, content=streamed(), headers=headers), 413)
    expect(staff.post(path, files={"file": ("large.pdf", b"x" * 1025, PDF)}), 413)
    expect(staff.post(path, files={"file": ("large.pdf", b"x" * 4000, PDF)}), 413)
    expect(staff.post(path, files={"wrong": ("sample.pdf", pdf_resume(), PDF)}), 422)
    assert expect(staff.get(path), 200) == []
    login(staff, members["CRM_USER"])
    expect(staff.post(path, content=streamed(), headers=headers), 403)


def test_portal_parsing_privacy_and_application_history(platform, monkeypatch):
    app, staff, members = platform
    mailed = capture_links(monkeypatch)
    login(staff, members["ADMIN"])
    company = expect(staff.post("/api/companies/", json={"name": "Portal Client"}), 201)
    job = expect(staff.post("/api/ats/jobs/", json={"name": "Portal role", "companyId": company["id"], "status": "Active"}), 201)
    expect(staff.put(f"/api/ats/jobs/{job['id']}/publication", json={"published": True}), 200)
    with TestClient(app) as candidate, TestClient(app) as other:
        verified_candidate(candidate, mailed, "member6@example.com")
        verified_candidate(other, mailed, "different@example.com")
        profile = expect(candidate.put(PORTAL + "/profile", json={"name": "Portal Candidate", "availability": "Available", "workExperience": "Internship"}), 200)
        assert profile["availability"] == "Available"
        doc = expect(upload(candidate, "resume.pdf", pdf_resume(), PDF), 201)
        assert doc["parseResult"]["status"] == "Parsed"
        path = f"{ATS}/{profile['id']}/documents"
        assert expect(staff.get(path), 200) == []
        expect(staff.get(f"{path}/{doc['id']}/download"), 404)
        reviewed = expect(candidate.put(PORTAL + "/resume/extraction", params={"resume_id": doc["id"]}, json={"name": "Portal Candidate", "skills": ["SQL"]}), 200)
        assert reviewed["reviewed"]["skills"] == ["SQL"]
        expect(other.put(PORTAL + "/resume/extraction", params={"resume_id": doc["id"]}, json={"name": "Bad"}), 404)
        own_other = expect(upload(other, "other.pdf", pdf_resume(), PDF), 201)
        expect(other.put(PORTAL + "/resume/extraction", params={"resume_id": doc["id"]}, json={"name": "Bad"}), 409)
        assert expect(other.get(PORTAL + "/resume"), 200)["id"] == own_other["id"]
        assert expect(candidate.get(PORTAL + "/resume"), 200)["parseResult"]["reviewed"]["skills"] == ["SQL"]
        expect(candidate.get(path), 403)
        failed = expect(upload(candidate, "damaged.pdf", b"%PDF-1.4\ninvalid\n%%EOF", PDF), 201)
        assert failed["parseResult"]["status"] == "Failed"
        expect(candidate.put(PORTAL + "/resume/extraction", params={"resume_id": doc["id"]}, json={"name": "Stale review"}), 409)
        expect(candidate.post(PORTAL + "/resume/parse", params={"resume_id": doc["id"]}), 409)
        expect(candidate.get(PORTAL + "/resume/download", params={"resume_id": doc["id"]}), 409)
        expect(candidate.delete(PORTAL + "/resume", params={"resume_id": doc["id"]}), 409)
        assert expect(candidate.get(PORTAL + "/resume"), 200)["id"] == failed["id"]
        assert expect(candidate.post(PORTAL + "/resume/parse", params={"resume_id": failed["id"]}), 200)["status"] == "Failed"
        payload = {"jobId": job["id"], "resumeId": failed["id"], "consent": True}
        application = expect(candidate.post(PORTAL + "/applications", json=payload), 201)
        expect(candidate.post(PORTAL + "/applications", json=payload), 409)
        assert expect(staff.get(path), 200)[0]["id"] == failed["id"]
        expect(other.get(f"{PORTAL}/applications/{application['id']}/resume"), 404)
        assert expect(staff.get(ATS + "/?has_resume=true"), 200)["total"] == 1
        expect(staff.put(f"/api/ats/applications/{application['id']}/stage", json={"stage": "Screening"}), 200)
        assert expect(candidate.get(f"{PORTAL}/applications/{application['id']}"), 200)["stage"] == "Screening"


def test_hiring_manager_sees_only_submitted_resumes_for_assigned_jobs(platform, monkeypatch):
    app, staff, members = platform
    mailed = capture_links(monkeypatch)
    login(staff, members["ADMIN"])
    company = expect(staff.post("/api/companies/", json={"name": "Scoped client"}), 201)
    assigned = expect(staff.post("/api/ats/jobs/", json={"name": "Assigned", "companyId": company["id"],
        "status": "Active", "managerId": members["HIRING_MANAGER"]["id"]}), 201)
    unrelated = expect(staff.post("/api/ats/jobs/", json={"name": "Unrelated", "companyId": company["id"], "status": "Active"}), 201)
    for job in (assigned, unrelated):
        expect(staff.put(f"/api/ats/jobs/{job['id']}/publication", json={"published": True}), 200)
    with TestClient(app) as candidate:
        verified_candidate(candidate, mailed, "manager-scope@example.com")
        candidate_id = expect(candidate.get(PORTAL + "/profile"), 200)["id"]
        first = expect(upload(candidate, "assigned.pdf", pdf_resume(), PDF), 201)
        application = expect(candidate.post(PORTAL + "/applications", json={"jobId": assigned["id"], "resumeId": first["id"], "consent": True}), 201)
        second = expect(upload(candidate, "unrelated.pdf", pdf_resume(), PDF), 201)
        hidden_application = expect(candidate.post(PORTAL + "/applications", json={"jobId": unrelated["id"], "resumeId": second["id"], "consent": True}), 201)
        private = expect(upload(candidate, "private.pdf", pdf_resume(), PDF), 201)
        path = f"{ATS}/{candidate_id}/documents"
        assert {item["id"] for item in expect(staff.get(path), 200)} == {first["id"], second["id"]}
        login(staff, members["HIRING_MANAGER"])
        assert [item["id"] for item in expect(staff.get(path), 200)] == [first["id"]]
        allowed = staff.get(f"{path}/{first['id']}/download")
        assert allowed.status_code == 200 and allowed.content == pdf_resume()
        assert allowed.headers["cache-control"] == "no-store" and allowed.headers["content-disposition"].startswith("attachment")
        for document in (second, private):
            expect(staff.get(f"{path}/{document['id']}/download"), 404)
        expect(staff.get(f"/api/ats/applications/{hidden_application['id']}/resume"), 404)
        assert staff.get(f"/api/ats/applications/{application['id']}/resume").status_code == 200
        assert expect(staff.get("/api/ats/applications", params={"candidate_id": candidate_id}), 200)["total"] == 1


def test_private_s3_document_contract_without_cloud_access(platform, monkeypatch):
    app, staff, members = platform
    login(staff, members["ADMIN"])
    candidate = expect(staff.post(ATS + "/", json={"name": "S3 test candidate"}), 201)
    app.state.settings = replace(app.state.settings, s3_bucket="member6-test-only")
    stored = {}
    class FakeS3:
        def put_object(self, **values):
            assert values["ServerSideEncryption"] == "AES256"
            stored[values["Key"]] = values["Body"]
        def get_object(self, **values):
            return {"Body": BytesIO(stored[values["Key"]])}
        def generate_presigned_url(self, _action, **values):
            assert values["ExpiresIn"] == 300
            assert values["Params"]["ResponseCacheControl"] == "private, no-store"
            return "https://example.invalid/test-only"
    monkeypatch.setattr("backend.document_api.get_s3", lambda _request: (FakeS3(), "member6-test-only"))
    path = f"{ATS}/{candidate['id']}/documents"
    document = expect(staff.post(path, files={"file": ("sample.pdf", pdf_resume(), PDF)}), 201)
    assert "objectKey" not in document and document["parseResult"]["status"] == "Parsed"
    assert expect(staff.post(f"{path}/{document['id']}/parse"), 200)["status"] == "Parsed"
    assert staff.get(f"{path}/{document['id']}/download", follow_redirects=False).headers["location"] == "https://example.invalid/test-only"


def test_s3_client_unavailable_returns_service_error(platform, monkeypatch):
    app, staff, members = platform
    login(staff, members["ADMIN"])
    candidate = expect(staff.post(ATS + "/", json={"name": "Storage outage"}), 201)
    app.state.settings = replace(app.state.settings, s3_bucket="member6-test-only")
    def unavailable(*args, **kwargs):
        raise NoCredentialsError()
    monkeypatch.setattr("backend.document_api.boto3.client", unavailable)
    path = f"{ATS}/{candidate['id']}/documents"
    expect(staff.post(path, files={"file": ("resume.pdf", pdf_resume(), PDF)}), 503)
    assert expect(staff.get(path), 200) == []
    # Database fallback is for local installations, never a silent substitute
    # when production's private document bucket is missing.
    app.state.settings = replace(app.state.settings, s3_bucket=None, production=True)
    with TestClient(app, base_url="https://example.test") as secure_staff:
        login(secure_staff, members["ADMIN"])
        expect(secure_staff.post(path, files={"file": ("resume.pdf", pdf_resume(), PDF)}), 503)
        assert expect(secure_staff.get(path), 200) == []


def test_candidate_migration_preserves_and_indexes_existing_data(database, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    config = Config(str(ROOT / "database" / "alembic.ini"))
    command.upgrade(config, "20261218_company_verification")
    engine = build_engine(database)
    candidate_id, document_id = str(uuid4()), str(uuid4())
    company_id, job_id, application_id, staff_document_id = (str(uuid4()) for _ in range(4))
    with engine.begin() as db:
        schema = "hireflow_ats" if db.dialect.name == "postgresql" else None
        old = Table("candidates", MetaData(), schema=schema, autoload_with=db)
        docs = Table("candidate_documents", MetaData(), schema=schema, autoload_with=db)
        remote = Table("candidateDocuments", MetaData(), schema=schema, autoload_with=db)
        from backend.auth import new_user, now
        candidate_user = new_user(db, name="Existing account", email="existing@example.com", role="CANDIDATE")
        staff_user = new_user(db, name="Existing recruiter", email="recruiter@example.com", role="RECRUITER")
        db.execute(old.insert().values(id=candidate_id, name="Existing record", searchText="existing record",
            emailKey="existing@example.com", userId=candidate_user["id"],
            details={"phone": "+1 (555) 123-4567", "name": "Existing record", "email": "existing@example.com"}))
        db.execute(docs.insert().values(id=document_id, candidateId=candidate_id, fileName="old.pdf", mimeType=PDF,
            size=len(pdf_resume()), content=pdf_resume(), uploadedAt=now()))
        db.execute(remote.insert().values(id=staff_document_id, candidateId=candidate_id, filename="old-staff.pdf",
            objectKey="synthetic-existing-object", contentType=PDF, fileSize=100, uploadedBy=staff_user["id"]))
        db.execute(t.companies.insert().values(id=company_id, name="Existing company", nameKey="existing company",
                                              searchText="existing company", status="Active", details={}))
        db.execute(t.jobs.insert().values(id=job_id, name="Existing job", companyId=company_id, status="Active",
                                         openings=1, searchText="existing job", details={}))
        db.execute(t.applications.insert().values(id=application_id, candidateId=candidate_id, jobId=job_id,
            resumeId=document_id, name="Existing record", stage="Screening", searchText="existing record", details={}))
    command.upgrade(config, "head")
    with engine.connect() as db:
        record = db.execute(select(t.candidates).where(t.candidates.c.id == candidate_id)).mappings().one()
        assert record["phoneKey"] == "15551234567" and record["emailKey"] == "existing@example.com"
        assert record["userId"] == candidate_user["id"]
        row = db.execute(select(t.candidate_documents).where(t.candidate_documents.c.id == document_id)).mappings().one()
        assert row["parseResult"] is None and row["origin"] == "portal" and row["content"] == pdf_resume()
        stored = db.execute(select(t.s3_candidate_documents).where(t.s3_candidate_documents.c.id == staff_document_id)).mappings().one()
        assert stored["parseResult"] is None and stored["objectKey"] == "synthetic-existing-object"
        application = db.execute(select(t.applications).where(t.applications.c.id == application_id)).mappings().one()
        assert (application["candidateId"], application["jobId"], application["resumeId"], application["stage"]) == (candidate_id, job_id, document_id, "Screening")
    engine.dispose()
