from datetime import datetime, timedelta
from io import BytesIO
import re
from typing import Annotated, Literal
from xml.etree import ElementTree
from zipfile import ZipFile

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, HTTPException, Path, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints, model_validator
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import insert, select, text, update

from . import schema as t
from .ats_api import notify, set_application_stage, user_with_role
from .auth import ATS_WRITE, Actor, mail_ready, now, require
from .candidate_api import CandidateActor, owned_application
from .candidate_documents import PDF
from .contracts import Id
from .db import Db
from .local_recordings import LocalRecordingStore
from .outbound_mail import queue_candidate_mail
from .records import data, new_id, required

router = APIRouter(tags=["Screening"])
plans, attempts = t.screening_plans, t.screening_attempts
staff = "/api/ats/screening"
candidate = "/api/candidate/applications/{application_id}/exam"
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
DISCLOSURE = (
    "HireFlow records your shared exam tab or screen and webcam during the timed exam. "
    "Authorized HR staff may review the recordings, answers and browser activity flags for this application. "
    "You can stop sharing at any time. Contact HR if you prefer to discuss an alternative."
)


class Question(BaseModel):
    prompt: Prompt
    options: list[ShortText] = Field(min_length=2, max_length=6)
    correct: int = Field(ge=0, le=5)

    @model_validator(mode="after")
    def check_answer(self):
        if self.correct >= len(self.options) or len(set(self.options)) != len(self.options):
            raise ValueError("Choose a correct answer and enter distinct options")
        return self


class Plan(BaseModel):
    criteria: list[ShortText] = Field(min_length=1, max_length=30)
    minutes: int = Field(ge=1, le=120)
    questions: list[Question] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def check_criteria(self):
        if len({item.casefold() for item in self.criteria}) != len(self.criteria):
            raise ValueError("Enter distinct job criteria")
        return self


class ScreeningReview(BaseModel):
    evidence: dict[int, Prompt] = Field(default_factory=dict, max_length=30)
    exclude: set[int] = Field(default_factory=set, max_length=30)
    approve: bool = False


class Consent(BaseModel):
    accepted: Literal[True]


class Answers(BaseModel):
    answers: dict[int, int] = Field(max_length=50)


class Activity(BaseModel):
    event: Literal["tab hidden", "exited full screen", "screen sharing stopped", "webcam disconnected"]


class ResultReview(BaseModel):
    advance: bool
    notes: Prompt


class Assignment(BaseModel):
    interviewerId: Id


def row_for(db, table, foreign_key, key):
    return db.execute(select(table).where(foreign_key == key)).mappings().one_or_none()


def save(db, table, row, content, **values):
    if row:
        db.execute(update(table).where(table.c.id == row["id"]).values(content=content, **values))
    else:
        db.execute(insert(table).values(id=new_id(), content=content, **values))


def plan_for(db, job_id):
    return row_for(db, plans, plans.c.jobId, job_id)


def exam_for(db, application_id):
    return row_for(db, attempts, attempts.c.applicationId, application_id)


def require_plan(db, job_id):
    plan = plan_for(db, job_id)
    if not plan:
        raise HTTPException(409, "Prepare the job exam and matching criteria first")
    return plan["content"]


def require_exam(db, application_id):
    row = exam_for(db, application_id)
    if not row or not row["content"].get("invitedUntil"):
        raise HTTPException(404, "Exam invitation not found")
    return row


def validate_plan_job(db, job_id, *, lock=False):
    job = data(required(db, t.jobs, job_id, lock=lock))
    if not job.get("description"):
        raise HTTPException(409, "Enter the job description before preparing screening")
    return job


@router.get(staff + "/question-bank")
def question_bank(user: Actor, db: Db):
    require(user, ATS_WRITE)
    entries = db.execute(select(plans.c.content, t.jobs.c.name).join(
        t.jobs, t.jobs.c.id == plans.c.jobId,
    ).order_by(t.jobs.c.updatedAt.desc()).limit(30)).all()
    return [{"job": name, "questions": content["questions"]} for content, name in entries]


@router.get(staff + "/jobs/{job_id}")
def get_plan(job_id: Id, user: Actor, db: Db):
    require(user, ATS_WRITE)
    required(db, t.jobs, job_id)
    plan = plan_for(db, job_id)
    return plan["content"] if plan else None


@router.put(staff + "/jobs/{job_id}")
def put_plan(job_id: Id, body: Plan, user: Actor, db: Db):
    require(user, ATS_WRITE)
    validate_plan_job(db, job_id, lock=True)
    plan = plan_for(db, job_id)
    if plan and plan["content"].get("published"):
        raise HTTPException(409, "The exam is fixed once invitations have been issued")
    content = {**body.model_dump(), "version": new_id()}
    save(db, plans, plan, content, jobId=job_id)
    return content


def get_resume_text(db, app):
    docs = t.candidate_documents
    row = db.execute(select(docs.c.mimeType, docs.c.content).where(
        docs.c.id == app["resumeId"], docs.c.candidateId == app["candidateId"],
    )).one_or_none()
    if not row:
        raise HTTPException(409, "This application has no submitted resume")
    try:
        if row.mimeType == PDF:
            pdf = PdfReader(BytesIO(row.content))
            text = " ".join(page.extract_text() or "" for page in pdf.pages[:30])
        else:
            with ZipFile(BytesIO(row.content)) as archive:
                with archive.open("word/document.xml") as document:
                    markup = document.read(2_000_001)
                if len(markup) > 2_000_000:
                    return ""
                root = ElementTree.fromstring(markup)
                text = " ".join(node.text or "" for node in root.iter(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                ))
    except (ValueError, OSError, RuntimeError, ElementTree.ParseError, KeyError, PyPdfError):
        return ""
    return re.sub(r"\s+", " ", text).casefold()


@router.get(staff + "/applications/{application_id}")
def get_screening(application_id: Id, user: Actor, db: Db):
    require(user, ATS_WRITE)
    app = required(db, t.applications, application_id)
    row = exam_for(db, application_id)
    plan = plan_for(db, app["jobId"])
    return {
        "plan": bool(plan),
        "currentReview": bool(plan and row and row["content"].get("planVersion") == plan["content"]["version"]),
        "screening": row["content"] if row else None,
        "interviewerId": row["interviewerId"] if row else None,
    }


@router.put(staff + "/applications/{application_id}/review")
def review(application_id: Id, body: ScreeningReview, user: Actor, db: Db):
    require(user, ATS_WRITE)
    app = required(db, t.applications, application_id, lock=True)
    if app["stage"] == "Withdrawn":
        raise HTTPException(409, "A withdrawn application cannot be screened")
    plan = require_plan(db, app["jobId"])
    row = exam_for(db, application_id)
    if row and row["content"].get("invitedUntil"):
        raise HTTPException(409, "Screening review is fixed after invitation")
    text = get_resume_text(db, app)
    if any(index < 0 or index >= len(plan["criteria"]) for index in set(body.evidence) | body.exclude):
        raise HTTPException(422, "Evidence must refer to a job criterion")
    matches = []
    for index, criterion in enumerate(plan["criteria"]):
        match = re.search(r"(?<!\w)" + re.escape(criterion.casefold()) + r"(?!\w)", text)
        evidence = body.evidence.get(index)
        excluded = index in body.exclude
        if excluded and not evidence:
            raise HTTPException(422, "Explain why each excluded match does not meet the job criterion")
        matches.append({
            "criterion": criterion,
            "matched": not excluded and bool(match or evidence),
            "excluded": excluded,
            "basis": "HR excluded match" if excluded else "HR resume evidence" if evidence else
                     "Resume text match" if match else "No evidence found",
            "evidence": evidence,
        })
    count = sum(item["matched"] for item in matches)
    eligible = count * 4 >= len(matches) * 3
    content = {
        "planVersion": plan["version"], "matches": matches, "eligible": eligible,
        "score": round(count * 100 / len(matches), 2), "reviewedBy": user.id if body.approve else None,
        "textAvailable": bool(text),
    }
    save(db, attempts, row, content, applicationId=application_id)
    return content


@router.post(staff + "/applications/{application_id}/send")
def send_test(application_id: Id, request: Request, user: Actor, db: Db):
    require(user, ATS_WRITE)
    app = required(db, t.applications, application_id)
    job = validate_plan_job(db, app["jobId"], lock=True)
    app = required(db, t.applications, application_id, lock=True)
    if app["stage"] == "Withdrawn":
        raise HTTPException(409, "A withdrawn application cannot be invited")
    plan = plan_for(db, job["id"])
    row = exam_for(db, application_id)
    state = row["content"] if row else {}
    if not plan or not state.get("eligible") or not state.get("reviewedBy") or state["planVersion"] != plan["content"]["version"]:
        raise HTTPException(409, "Complete HR review with a matching score of at least 75%")
    if state.get("invitedUntil"):
        return {"status": "invited"}
    settings = request.app.state.settings
    if not mail_ready(settings) or not settings.candidate_mail_worker:
        raise HTTPException(503, "Test email delivery is not configured")
    if not (settings.exam_recordings_bucket or settings.exam_recordings_dir):
        raise HTTPException(503, "Exam recording storage is not configured")
    candidate_user = required(db, t.candidates, app["candidateId"])["userId"]
    if not candidate_user:
        raise HTTPException(409, "The applicant needs an active candidate account")
    user_with_role(db, candidate_user, {"CANDIDATE"})
    if app["stage"] == "Applied":
        set_application_stage(db, user, job, data(app), "Screening")
    save(db, plans, plan, {**plan["content"], "published": True})
    save(db, attempts, row, {**state, "invitedUntil": (now() + timedelta(days=7)).isoformat()})
    queue_candidate_mail(db, candidate_user, "HireFlow exam invitation",
                         f"Your exam for {job['name']} is ready. Sign in to take it within seven days.",
                         f"/candidate/applications/{application_id}/exam", required_delivery=True)
    return {"status": "invited"}


def timestamp(value):
    return datetime.fromisoformat(value)


def candidate_view(state, plan):
    return {
        "disclosure": DISCLOSURE,
        "durationMinutes": plan["minutes"],
        "expiresAt": state["invitedUntil"],
        "deadline": state.get("deadline"),
        "submitted": bool(state.get("submittedAt")) or
                     bool(state.get("deadline") and now() >= timestamp(state["deadline"])),
        "answers": state.get("answers", {}),
        "questions": [{key: question[key] for key in ("prompt", "options")} for question in plan["questions"]]
                     if state.get("deadline") and now() < timestamp(state["deadline"]) and not state.get("submittedAt") else [],
    }


@router.get(candidate)
def get_exam(application_id: Id, user: CandidateActor, db: Db):
    app = owned_application(application_id, user, db)
    return candidate_view(require_exam(db, application_id)["content"], require_plan(db, app["jobId"]))


@router.post(candidate + "/start")
def start_exam(application_id: Id, body: Consent, user: CandidateActor, db: Db):
    app = owned_application(application_id, user, db)
    application = required(db, t.applications, application_id, lock=True)
    if application["stage"] in ("Hired", "Rejected", "Withdrawn"):
        raise HTTPException(409, "This application is closed")
    row = require_exam(db, application_id)
    state = row["content"]
    plan = require_plan(db, app["jobId"])
    if not state.get("deadline"):
        stamp = now()
        if stamp >= timestamp(state["invitedUntil"]):
            raise HTTPException(410, "This exam invitation has expired")
        state = {**state, "consentedAt": stamp.isoformat(), "disclosure": DISCLOSURE,
                 "deadline": (stamp + timedelta(minutes=plan["minutes"])).isoformat(), "recordings": {}}
        save(db, attempts, row, state)
    return candidate_view(state, plan)


@router.post(candidate + "/activity")
def log_activity(application_id: Id, body: Activity, user: CandidateActor, db: Db):
    owned_application(application_id, user, db)
    application = required(db, t.applications, application_id, lock=True)
    if application["stage"] in ("Hired", "Rejected", "Withdrawn"):
        raise HTTPException(409, "This application is closed")
    row = require_exam(db, application_id)
    state = row["content"]
    if not state.get("deadline") or state.get("submittedAt") or now() >= timestamp(state["deadline"]):
        return {"logged": False}
    events = state.get("activity", [])
    if len(events) >= 250:
        return {"logged": False}
    save(db, attempts, row, {**state, "activity": [*events, {"event": body.event, "time": now().isoformat()}]})
    return {"logged": True}


def score_exam(answers, questions):
    return sum(answers.get(str(index)) == q["correct"] for index, q in enumerate(questions))


@router.put(candidate + "/answers")
@router.post(candidate + "/submit")
def save_answers(application_id: Id, body: Answers, request: Request, user: CandidateActor, db: Db):
    app = owned_application(application_id, user, db)
    application = required(db, t.applications, application_id, lock=True)
    if application["stage"] in ("Hired", "Rejected", "Withdrawn"):
        raise HTTPException(409, "This application is closed")
    row = require_exam(db, application_id)
    state = row["content"]
    if not state.get("deadline"):
        raise HTTPException(409, "Start the exam first")
    if state.get("submittedAt") or now() >= timestamp(state["deadline"]):
        return {"submitted": True}
    questions = require_plan(db, app["jobId"])["questions"]
    if any(index < 0 or index >= len(questions) or answer < 0 or answer >= len(questions[index]["options"])
           for index, answer in body.answers.items()):
        raise HTTPException(422, "Choose one of the available answers")
    answers = {str(key): value for key, value in body.answers.items()}
    state = {**state, "answers": answers}
    if request.method == "POST":
        state["submittedAt"] = now().isoformat()
    save(db, attempts, row, state)
    return {"submitted": request.method == "POST"}


def result_for(db, app, row):
    state = row["content"]
    deadline = state.get("deadline")
    if not deadline or (not state.get("submittedAt") and now() < timestamp(deadline)):
        raise HTTPException(409, "Exam results are available after submission")
    questions = require_plan(db, app["jobId"])["questions"]
    answers = state.get("answers", {})
    return {
        "correct": score_exam(answers, questions), "total": len(questions),
        "questions": questions, "answers": answers, "review": state.get("resultReview"),
        "recordings": {kind: list(parts) for kind, parts in state.get("recordings", {}).items()},
        "submittedAt": state.get("submittedAt") or deadline,
        "activity": state.get("activity", []),
    }


@router.get(staff + "/applications/{application_id}/results")
def results(application_id: Id, request: Request, user: Actor, db: Db):
    require(user, ATS_WRITE)
    app = required(db, t.applications, application_id)
    row = require_exam(db, application_id)
    result = result_for(db, app, row)
    result["recordingDownloadReady"] = now() > recording_upload_until(row["content"])
    settings = request.app.state.settings
    result["canConfirmRecordingDownload"] = bool(settings.exam_recordings_dir or settings.exam_recordings_bucket)
    result["deletedRecordings"] = row["content"].get("deletedRecordings", [])
    return result


@router.put(staff + "/applications/{application_id}/results")
def review_result(application_id: Id, body: ResultReview, user: Actor, db: Db):
    require(user, ATS_WRITE)
    application = required(db, t.applications, application_id)
    job = required(db, t.jobs, application["jobId"], lock=True)
    app = data(required(db, t.applications, application_id, lock=True))
    row = require_exam(db, application_id)
    result_for(db, app, row)
    if app["stage"] not in {"Offer", "Hired"}:
        set_application_stage(db, user, job, app, "Interview" if body.advance else "Rejected")
    review_data = {**body.model_dump(), "reviewedBy": user.id, "reviewedAt": now().isoformat()}
    save(db, attempts, row, {**row["content"], "resultReview": review_data},
         interviewerId=row["interviewerId"] if body.advance else None)
    return review_data


@router.put(staff + "/applications/{application_id}/interviewer")
def assign(application_id: Id, body: Assignment, user: Actor, db: Db):
    require(user, ATS_WRITE)
    app = required(db, t.applications, application_id, lock=True)
    row = require_exam(db, application_id)
    if not (result_for(db, app, row)["review"] or {}).get("advance"):
        raise HTTPException(409, "Approve the completed exam for interview first")
    user_with_role(db, body.interviewerId, {"HIRING_MANAGER", "INTERVIEWER"}, lock=True)
    if row["interviewerId"] != body.interviewerId:
        save(db, attempts, row, {**row["content"], "assignedAt": now().isoformat()}, interviewerId=body.interviewerId)
        notify(db, [body.interviewerId], f"Candidate assigned for interview: {app['name']}"[:300],
               "/ats/assignments", user.id)
    return {"interviewerId": body.interviewerId}


def recording_store(request):
    settings = request.app.state.settings
    if settings.exam_recordings_dir:
        return LocalRecordingStore(settings.exam_recordings_dir, settings.exam_recordings_max_bytes), None
    bucket = settings.exam_recordings_bucket
    if not bucket:
        raise HTTPException(503, "Exam recording storage is unavailable")
    client = boto3.client("s3", region_name=request.app.state.settings.aws_region, config=Config(connect_timeout=4, read_timeout=12, retries={"max_attempts": 1}))
    return client, bucket


def recording_prefix(attempt_id, kind, session):
    return f"hireflow-exams/{attempt_id}/{kind}/{session}/"


def recording_key(attempt_id, kind, session, sequence):
    return f"{recording_prefix(attempt_id, kind, session)}{sequence}.webm"


def delete_s3_recording(client, bucket, attempt_id, kind, session, count):
    keys = {recording_key(attempt_id, kind, session, index) for index in range(count)}
    versioning = client.get_bucket_versioning(Bucket=bucket).get("Status")
    if versioning not in {"Enabled", "Suspended"}:
        for key in sorted(keys):
            client.delete_object(Bucket=bucket, Key=key)
        return

    prefix = recording_prefix(attempt_id, kind, session)
    versions, markers = [], []
    for page in client.get_paginator("list_object_versions").paginate(Bucket=bucket, Prefix=prefix):
        versions.extend(entry for entry in page.get("Versions", []) if entry["Key"] in keys)
        markers.extend(entry for entry in page.get("DeleteMarkers", []) if entry["Key"] in keys)
    for entry in [*reversed(versions), *markers]:
        client.delete_object(Bucket=bucket, Key=entry["Key"], VersionId=entry["VersionId"])


def recording_upload_until(state):
    return timestamp(state.get("submittedAt") or state["deadline"]) + timedelta(minutes=2)


def lock_local_recording_store(db):
    if db.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(48201620261205)"))


def mark_recording_download(engine, application_id, kind, session, user_id):
    with engine.begin() as db:
        if db.dialect.name == "sqlite":
            db.exec_driver_sql("BEGIN IMMEDIATE")
        required(db, t.applications, application_id, lock=True)
        row = require_exam(db, application_id)
        state = row["content"]
        if not state.get("recordings", {}).get(kind, {}).get(session):
            return
        downloads = state.setdefault("recordingDownloads", {})
        recipients = downloads.setdefault(f"{kind}/{session}", [])
        if user_id not in recipients:
            recipients.append(user_id)
            save(db, attempts, row, state)


@router.put(candidate + "/recordings/{kind}/{session}/{sequence}", status_code=204)
async def record_chunk(application_id: Id, kind: Literal["screen", "webcam"], session: Id,
                       sequence: Annotated[int, Path(ge=0, le=2000)], request: Request,
                       user: CandidateActor, db: Db):
    owned_application(application_id, user, db)
    payload = bytearray()
    if request.headers.get("content-type", "").split(";")[0] != "video/webm":
        raise HTTPException(415, "Recording format must be WebM")
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 6 * 1024 * 1024:
            raise HTTPException(413, "Recording segment is too large")
        payload.extend(chunk)
    if not payload:
        raise HTTPException(422, "Recording segment is empty")
    await run_recording_write(db, application_id, kind, session, sequence, request, bytes(payload))


async def run_recording_write(db, application_id, kind, session, sequence, request, payload):
    from starlette.concurrency import run_in_threadpool

    def persist():
        required(db, t.applications, application_id, lock=True)
        row = require_exam(db, application_id)
        state = row["content"]
        if not state.get("deadline") or now() > recording_upload_until(state):
            raise HTTPException(409, "The recording upload window has closed")
        recordings = state["recordings"]
        sessions = recordings.setdefault(kind, {})
        expected = sessions.get(session, 0)
        if sequence < expected:
            return
        if sequence != expected or (session not in sessions and len(sessions) >= 10):
            raise HTTPException(409, "Recording segments must be uploaded in order")
        try:
            client, bucket = recording_store(request)
            if isinstance(client, LocalRecordingStore):
                lock_local_recording_store(db)
            client.put_object(Bucket=bucket, Key=recording_key(row["id"], kind, session, sequence),
                              Body=payload, ContentType="video/webm", ServerSideEncryption="AES256")
        except (BotoCoreError, ClientError, OSError) as exc:
            raise HTTPException(503, "Could not save recording segment") from exc
        sessions[session] = expected + 1
        save(db, attempts, row, state)

    await run_in_threadpool(persist)


@router.get(staff + "/applications/{application_id}/recordings/{kind}/{session}")
def recording(application_id: Id, kind: Literal["screen", "webcam"], session: Id,
              request: Request, user: Actor, db: Db, download: bool = False):
    require(user, ATS_WRITE)
    app = required(db, t.applications, application_id)
    row = require_exam(db, application_id)
    result_for(db, app, row)
    count = row["content"].get("recordings", {}).get(kind, {}).get(session)
    if not count:
        raise HTTPException(404, "Recording not found")
    if download and now() <= recording_upload_until(row["content"]):
        raise HTTPException(409, "Wait for the remaining recording segments before downloading")
    client, bucket = recording_store(request)

    def video():
        for index in range(count):
            response = client.get_object(Bucket=bucket, Key=recording_key(row["id"], kind, session, index))
            stream = response["Body"]
            try:
                if isinstance(client, LocalRecordingStore):
                    yield from iter(lambda: stream.read(128 * 1024), b"")
                else:
                    yield from stream.iter_chunks(128 * 1024)
            finally:
                stream.close()
        if download:
            mark_recording_download(request.app.state.engine, application_id, kind, session, user.id)

    disposition = "attachment" if download else "inline"
    return StreamingResponse(video(), media_type="video/webm", headers={
        "Content-Disposition": f'{disposition}; filename="exam-{kind}-{session}.webm"',
        "Cache-Control": "private, no-store",
    })


@router.post(staff + "/applications/{application_id}/recordings/{kind}/{session}/confirm-download",
             status_code=204)
def confirm_recording_download(application_id: Id, kind: Literal["screen", "webcam"], session: Id,
                               request: Request, user: Actor, db: Db):
    require(user, ATS_WRITE)
    app = required(db, t.applications, application_id, lock=True)
    row = require_exam(db, application_id)
    result_for(db, app, row)
    state = row["content"]
    if now() <= recording_upload_until(state):
        raise HTTPException(409, "Wait for the remaining recording segments before confirming")
    deleted = state.get("deletedRecordings", [])
    if any(entry["kind"] == kind and entry["session"] == session for entry in deleted):
        return
    recordings = state.get("recordings", {})
    sessions = recordings.get(kind, {})
    count = sessions.get(session)
    if not count:
        raise HTTPException(404, "Recording not found")
    downloads = state.get("recordingDownloads", {})
    if user.id not in downloads.get(f"{kind}/{session}", []):
        raise HTTPException(409, "Download this recording before confirming deletion")
    client, bucket = recording_store(request)
    try:
        if isinstance(client, LocalRecordingStore):
            lock_local_recording_store(db)
            for index in range(count):
                client.delete_object(Key=recording_key(row["id"], kind, session, index))
        else:
            delete_s3_recording(client, bucket, row["id"], kind, session, count)
    except (BotoCoreError, ClientError, OSError) as exc:
        raise HTTPException(503, "Could not delete all recording segments. Retry the confirmation.") from exc
    del sessions[session]
    downloads.pop(f"{kind}/{session}", None)
    save(db, attempts, row, {**state, "recordings": recordings, "deletedRecordings": [
        *deleted, {"kind": kind, "session": session, "deletedBy": user.id, "deletedAt": now().isoformat()},
    ]})


@router.get(staff + "/assignments")
def my_assignments(user: Actor, db: Db):
    require(user, {"HIRING_MANAGER", "INTERVIEWER"})
    entries = db.execute(select(attempts).where(attempts.c.interviewerId == user.id)).mappings().all()
    result = []
    for row in entries:
        app = required(db, t.applications, row["applicationId"])
        job = data(required(db, t.jobs, app["jobId"]))
        exam = result_for(db, app, row)
        resume = db.execute(select(t.candidate_documents.c.fileName, t.candidate_documents.c.mimeType,
                                   t.candidate_documents.c.size).where(t.candidate_documents.c.id == app["resumeId"],
                                     t.candidate_documents.c.candidateId == app["candidateId"])).mappings().one_or_none()
        scheduled = db.execute(select(t.interviews.c.id, t.interviews.c.status).where(
            t.interviews.c.applicationId == app["id"], t.interviews.c.interviewerId == user.id,
        ).order_by(t.interviews.c.startsAt.desc(), t.interviews.c.id).limit(1)).one_or_none()
        result.append({
            "applicationId": row["applicationId"], "candidate": app["name"], "job": job["name"],
            "description": job.get("description"), "hasResume": bool(app["resumeId"]),
            "screeningScore": row["content"]["score"], "correct": exam["correct"], "total": exam["total"],
            "assignedAt": row["content"].get("assignedAt"), "applicationStatus": app["stage"],
            "interviewId": scheduled.id if scheduled else None,
            "interviewStatus": scheduled.status if scheduled else None, "resume": dict(resume) if resume else None,
            "exam": {"questions": exam["questions"], "answers": exam["answers"], "submittedAt": exam["submittedAt"]},
        })
    return result


@router.get(staff + "/assignments/{application_id}/resume")
def assigned_resume(application_id: Id, user: Actor, db: Db, inline: bool = False):
    from .candidate_documents import resume_response

    require(user, {"HIRING_MANAGER", "INTERVIEWER"})
    row = exam_for(db, application_id)
    if not row or row["interviewerId"] != user.id:
        raise HTTPException(404, "Assignment not found")
    app = required(db, t.applications, application_id)
    return resume_response(db, app["resumeId"], app["candidateId"], inline=inline)
