from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import insert, select, update
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from . import schema as t
from .auth import ATS_READ, ATS_WRITE, Actor, now, require
from .ats_api import ats_scope
from .candidate_documents import resume_response, staff_visible_documents, valid_resume_content
from .contracts import Id
from .db import Db
from .resume_parser import DOCX, PDF, ResumeInformation, ResumeParsing, parse_resume, reviewed_parsing


router = APIRouter(prefix="/api/ats/candidates", tags=["Candidate Documents"])
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_MULTIPART_SIZE = MAX_FILE_SIZE + 64 * 1024
LEGACY_DOC = "application/msword"
ALLOWED_TYPES = {".pdf": PDF, ".doc": LEGACY_DOC, ".docx": DOCX}


class DocumentView(BaseModel):
    id: Id
    candidateId: Id
    filename: str
    contentType: str
    fileSize: int
    createdAt: datetime
    origin: str = "staff"
    parseResult: ResumeParsing | None = None


def get_s3(request: Request):
    settings = request.app.state.settings
    if not settings.s3_bucket:
        raise HTTPException(503, "Document storage is not configured")
    try:
        return boto3.client("s3", region_name=settings.aws_region), settings.s3_bucket
    except (BotoCoreError, ClientError):
        raise HTTPException(503, "Document storage is temporarily unavailable") from None


def check_candidate(db, candidate_id, user, lock=False):
    query = select(t.candidates.c.id).where(t.candidates.c.id == candidate_id, *ats_scope(t.candidates, user))
    if lock:
        query = query.with_for_update()
    if db.scalar(query) is None:
        raise HTTPException(404, "Candidate not found")


async def read_staff_upload(candidate_id: Id, request: Request, user: Actor, db: Db):
    # FastAPI normally parses UploadFile before resolving authentication. Read
    # the multipart body explicitly so unauthorized and oversized uploads
    # cannot spool an unlimited file to disk.
    require(user, ATS_WRITE)
    check_candidate(db, candidate_id, user)
    settings = request.app.state.settings
    if settings.production and not settings.s3_bucket:
        raise HTTPException(503, "Document storage is not configured")
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "multipart/form-data":
        raise HTTPException(415, "Upload a multipart document")
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdecimal() and (len(declared) > 12 or int(declared) > MAX_MULTIPART_SIZE):
        raise HTTPException(413, "Maximum file size is 10 MB")

    async def bounded_body():
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_MULTIPART_SIZE:
                raise HTTPException(413, "Maximum file size is 10 MB")
            yield chunk

    try:
        form = await MultiPartParser(request.headers, bounded_body(), max_files=1, max_fields=0).parse()
    except MultiPartException:
        raise HTTPException(400, "Upload a single valid document") from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(422, "Choose a document to upload")
        content = await file.read(MAX_FILE_SIZE + 1)
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(413, "Maximum file size is 10 MB")
        return file.filename, content
    finally:
        await form.close()


StaffUpload = Annotated[tuple[str | None, bytes], Depends(read_staff_upload)]


def local_view(row):
    return DocumentView(id=row["id"], candidateId=row["candidateId"], filename=row["fileName"],
                        contentType=row["mimeType"], fileSize=row["size"], createdAt=row["uploadedAt"],
                        origin=row["origin"], parseResult=row["parseResult"])


def s3_view(row):
    return DocumentView.model_validate({key: row[key] for key in
        ("id", "candidateId", "filename", "contentType", "fileSize", "createdAt", "parseResult")})


def document_lookup(db, candidate_id, document_id, user, *, lock=False, include_content=False):
    check_candidate(db, candidate_id, user, lock=lock)
    local = t.candidate_documents
    fields = list(local.c) if include_content else [column for column in local.c if column.name != "content"]
    query = select(*fields).where(local.c.id == document_id, local.c.candidateId == candidate_id,
                                 staff_visible_documents(ats_scope(t.applications, user)))
    row = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if row:
        return local, row
    remote = t.s3_candidate_documents
    query = select(remote).where(remote.c.id == document_id, remote.c.candidateId == candidate_id)
    row = db.execute(query.with_for_update() if lock else query).mappings().one_or_none()
    if row:
        return remote, row
    raise HTTPException(404, "Document not found")


@router.post("/{candidate_id}/documents", response_model=DocumentView, status_code=201, openapi_extra={
    "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}
    }}}}
})
def upload_document(candidate_id: Id, request: Request, db: Db, user: Actor, upload: StaffUpload):
    require(user, ATS_WRITE)
    check_candidate(db, candidate_id, user, lock=True)
    original_name, content = upload
    original = (original_name or "document").replace("\\", "/").split("/")[-1]
    filename = "".join(char for char in original if char.isprintable() and char not in ":").strip()[:255]
    extension = Path(filename).suffix.lower()
    media = ALLOWED_TYPES.get(extension)
    if not media:
        raise HTTPException(415, "Only PDF, DOC and DOCX files are allowed")
    if not content:
        raise HTTPException(400, "The uploaded file is empty")
    if media == LEGACY_DOC:
        valid = content.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    else:
        valid = valid_resume_content(content, media)
    if not valid:
        raise HTTPException(422, "File content does not match its extension")
    parsing = parse_resume(content, media)
    if not request.app.state.settings.s3_bucket and not request.app.state.settings.production:
        # Staff uploads share the existing protected database storage in local
        # installations, without replacing the candidate's current resume.
        local = t.candidate_documents
        filename = filename[:180 - len(extension)] + extension if len(filename) > 180 else filename
        row = db.execute(insert(local).values(id=str(uuid4()), candidateId=candidate_id, fileName=filename,
            mimeType=media, size=len(content), content=content, uploadedAt=now(), retiredAt=now(),
            origin="staff", parseResult=parsing).returning(local)).mappings().one()
        return local_view(row)

    s3, bucket = get_s3(request)
    object_key = f"candidate-documents/{candidate_id}/{uuid4()}"
    try:
        s3.put_object(Bucket=bucket, Key=object_key, Body=content, ContentType=media, ServerSideEncryption="AES256")
    except (BotoCoreError, ClientError):
        raise HTTPException(502, "Could not upload document to private storage")
    try:
        remote = t.s3_candidate_documents
        row = db.execute(insert(remote).values(id=str(uuid4()), candidateId=candidate_id, filename=filename,
            objectKey=object_key, contentType=media, fileSize=len(content), uploadedBy=user.id,
            parseResult=parsing).returning(remote)).mappings().one()
    except SQLAlchemyError:
        try:
            s3.delete_object(Bucket=bucket, Key=object_key)
        except (BotoCoreError, ClientError):
            pass
        raise
    return s3_view(row)


@router.get("/{candidate_id}/documents", response_model=list[DocumentView])
def list_documents(candidate_id: Id, db: Db, user: Actor):
    require(user, ATS_READ)
    check_candidate(db, candidate_id, user)
    local = t.candidate_documents
    fields = [column for column in local.c if column.name != "content"]
    stored = db.execute(select(*fields).where(local.c.candidateId == candidate_id,
                        staff_visible_documents(ats_scope(t.applications, user)))).mappings()
    documents = [local_view(row) for row in stored]
    remote = t.s3_candidate_documents
    documents.extend(s3_view(row) for row in db.execute(select(remote).where(remote.c.candidateId == candidate_id)).mappings())
    return sorted(documents, key=lambda item: (item.createdAt.replace(tzinfo=UTC) if item.createdAt.tzinfo is None
                                               else item.createdAt, item.id), reverse=True)


@router.get("/{candidate_id}/documents/{document_id}/download")
def download_document(candidate_id: Id, document_id: Id, request: Request, db: Db, user: Actor):
    require(user, ATS_READ)
    table, row = document_lookup(db, candidate_id, document_id, user)
    if table is t.candidate_documents:
        return resume_response(db, document_id, candidate_id)
    s3, bucket = get_s3(request)
    try:
        url = s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": row["objectKey"],
            "ResponseContentDisposition": f"attachment; filename*=UTF-8''{quote(row['filename'], safe='')}",
            "ResponseCacheControl": "private, no-store"}, ExpiresIn=300)
    except (BotoCoreError, ClientError):
        raise HTTPException(502, "Could not create document download link")
    return RedirectResponse(url, status_code=302)


@router.post("/{candidate_id}/documents/{document_id}/parse", response_model=ResumeParsing)
def parse_document(candidate_id: Id, document_id: Id, request: Request, db: Db, user: Actor):
    require(user, ATS_WRITE)
    table, row = document_lookup(db, candidate_id, document_id, user, lock=True, include_content=True)
    if table is t.candidate_documents:
        content, media = row["content"], row["mimeType"]
    else:
        s3, bucket = get_s3(request)
        try:
            stream = s3.get_object(Bucket=bucket, Key=row["objectKey"])["Body"]
            try:
                content = stream.read(MAX_FILE_SIZE + 1)
            finally:
                stream.close()
        except (BotoCoreError, ClientError):
            raise HTTPException(502, "Could not read document from private storage")
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(413, "Document exceeds the parsing limit")
        media = row["contentType"]
    result = parse_resume(content, media)
    if row["parseResult"] and row["parseResult"].get("reviewed"):
        result.update(reviewed=row["parseResult"]["reviewed"], reviewedAt=row["parseResult"].get("reviewedAt"))
    db.execute(update(table).where(table.c.id == document_id).values(parseResult=result))
    return result


@router.put("/{candidate_id}/documents/{document_id}/extraction", response_model=ResumeParsing)
def review_document(candidate_id: Id, document_id: Id, body: ResumeInformation, db: Db, user: Actor):
    require(user, ATS_WRITE)
    table, row = document_lookup(db, candidate_id, document_id, user, lock=True)
    result = reviewed_parsing(row["parseResult"], body, now())
    db.execute(update(table).where(table.c.id == document_id).values(parseResult=result))
    return result
