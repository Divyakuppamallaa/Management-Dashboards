from datetime import datetime
from io import BytesIO
from pathlib import PurePosixPath
import re
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, select, update

from . import schema as t
from .auth import now
from .contracts import Id
from .resume_parser import DOCX, PDF, ResumeParsing

METADATA = tuple(t.candidate_documents.c[name] for name in ("id", "fileName", "mimeType", "size", "uploadedAt", "parseResult"))


class Resume(BaseModel):
    id: Id
    fileName: str
    mimeType: str
    size: int
    uploadedAt: datetime
    parseResult: ResumeParsing | None = None


async def read_resume(request: Request, filename: str):
    limit = request.app.state.settings.resume_max_bytes
    declared_length = request.headers.get("content-length", "")
    if declared_length.isascii() and declared_length.isdecimal() and (len(declared_length) > 12 or int(declared_length) > limit):
        raise HTTPException(413, "Resume exceeds the upload limit")
    if re.search(r'[\\/:\x00-\x1f\x7f]', filename) or filename in {".", ".."}:
        raise HTTPException(422, "Choose a file with a valid filename")
    extension = PurePosixPath(filename).suffix.lower()
    media = {".pdf": PDF, ".docx": DOCX}.get(extension)
    if not media or request.headers.get("content-type", "").split(";", 1)[0].lower() not in {media, "application/octet-stream"}:
        raise HTTPException(415, "Upload a PDF or DOCX resume")
    contents = bytearray()
    async for chunk in request.stream():
        if len(contents) + len(chunk) > limit:
            raise HTTPException(413, "Resume exceeds the upload limit")
        contents.extend(chunk)
    content = bytes(contents)
    if not valid_resume_content(content, media):
        raise HTTPException(422, "The file content does not match its format")
    return media, content


def valid_resume_content(content, media):
    if media == PDF:
        return bool(re.match(rb"%PDF-[12]\.\d[\r\n]", content)) and content.rstrip().endswith(b"%%EOF")
    return media == DOCX and is_docx(content)


def is_docx(content):
    try:
        with ZipFile(BytesIO(content)) as archive:
            members = archive.infolist()
            if (len(members) > 4096 or sum(entry.file_size for entry in members) > 100 * 1024 * 1024 or
                any(entry.flag_bits & 1 or re.search(r'(^/|\\|:|(^|/)\.\.(/|$)|vbaproject\.bin$)', entry.filename.lower())
                    for entry in members)):
                return False
            manifest = archive.getinfo("[Content_Types].xml")
            main = archive.getinfo("word/document.xml")
            return (manifest.file_size <= 65536 and main.file_size > 0 and
                    b"wordprocessingml.document.main+xml" in archive.read(manifest))
    except (BadZipFile, KeyError, OSError, RuntimeError, NotImplementedError):
        return False


def current_resume(db, candidate_id):
    return db.execute(select(*METADATA).where(t.candidate_documents.c.candidateId == candidate_id,
                      t.candidate_documents.c.origin == "portal",
                      t.candidate_documents.c.retiredAt.is_(None))).mappings().one_or_none()


def staff_visible_documents(application_filters=()):
    """Staff documents and portal documents explicitly submitted to visible jobs."""
    documents = t.candidate_documents
    submitted = select(t.applications.c.id).where(t.applications.c.resumeId == documents.c.id,
                        t.applications.c.candidateId == documents.c.candidateId, *application_filters).exists()
    return (documents.c.origin == "staff") | submitted


def retire_resume(db, document_id):
    doc = t.candidate_documents
    attached = select(t.applications.c.id).where(t.applications.c.resumeId == doc.c.id).exists()
    removed = db.execute(delete(doc).where(doc.c.id == document_id, ~attached))
    if not removed.rowcount:
        db.execute(update(doc).where(doc.c.id == document_id).values(retiredAt=now()))


def resume_response(db, document_id, candidate_id, *, inline=False):
    doc = t.candidate_documents
    row = db.execute(select(doc.c.fileName, doc.c.mimeType, doc.c.content).where(
        doc.c.id == document_id, doc.c.candidateId == candidate_id,
    )).one_or_none()
    if row is None:
        raise HTTPException(404, "Resume not found")
    disposition = "inline" if inline and row.mimeType == PDF else "attachment"
    return Response(row.content, media_type=row.mimeType, headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row.fileName, safe='')}",
        "Content-Security-Policy": "sandbox; default-src 'none'", "X-Content-Type-Options": "nosniff",
    })
