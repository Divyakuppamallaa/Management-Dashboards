from datetime import datetime
from io import BytesIO
import re
from typing import Literal
from xml.etree import ElementTree
from zipfile import ZipFile

from pydantic import BaseModel, EmailStr, Field, TypeAdapter, ValidationError, field_validator
from pypdf import PdfReader, apply_configuration

from .candidate_identity import phone_key
from .contracts import Input, Long, Short, Years


PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_TEXT = 100_000
MAX_XML = 2_000_000
PDF_STREAM_LIMIT = 20 * 1024 * 1024
EMAIL_PATTERN = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@(?:[\w-]{1,63}\.){1,8}[A-Za-z]{2,63}(?![\w.-])")
PHONE_PATTERN = re.compile(r"\+?\d[\d ()\-.]{6,24}\d")


class ResumeInformation(Input):
    name: Short | None = None
    email: EmailStr | None = None
    phone: Short | None = None
    skills: list[Short] = Field(default_factory=list, max_length=100)
    education: Long | None = None
    experience: Long | None = None
    yearsExperience: Years | None = None

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value):
        if value and not phone_key(value):
            raise ValueError("Enter a phone number with 7 to 15 digits")
        return value or None


class ResumeParsing(BaseModel):
    status: Literal["Not parsed", "Parsed", "Unreadable", "Failed", "Unsupported"] = "Not parsed"
    message: str | None = None
    extracted: ResumeInformation | None = None
    reviewed: ResumeInformation | None = None
    reviewedAt: datetime | None = None


def extract_text(content: bytes, media: str) -> str:
    if media == PDF:
        # Limits are scoped to this extraction, independently of screening.
        with apply_configuration(maximum_declared_stream_length=PDF_STREAM_LIMIT,
                array_based_stream_maximum_output_length=PDF_STREAM_LIMIT,
                zlib_maximum_output_length=PDF_STREAM_LIMIT, lzw_maximum_output_length=PDF_STREAM_LIMIT,
                run_length_maximum_output_length=PDF_STREAM_LIMIT, brotli_maximum_output_length=PDF_STREAM_LIMIT,
                stream_decoding_work_maximum_length=3 * PDF_STREAM_LIMIT,
                page_tree_maximum_entries=1000, page_tree_maximum_page_entries=1000,
                xform_maximum_invocations_per_extraction=500, jbig2dec_binary=None, disable_legacy_handling=True):
            reader = PdfReader(BytesIO(content), root_object_recovery_limit=500,
                               xref_stream_maximum_entries=100_000, xref_rebuild_maximum_entries=100_000)
            if reader.is_encrypted:
                return ""
            parts = []
            length = 0
            for index, page in enumerate(reader.pages):
                if index >= 30 or length >= MAX_TEXT:
                    break
                text = (page.extract_text() or "")[:MAX_TEXT - length]
                parts.append(text)
                length += len(text)
            return "\n".join(parts)
    if media == DOCX:
        with ZipFile(BytesIO(content)) as archive:
            with archive.open("word/document.xml") as document:
                markup = document.read(MAX_XML + 1)
        # Null-byte removal makes the declaration check work for UTF-16/32
        # encoded XML as well as UTF-8. The original XML is passed to the parser.
        if len(markup) > MAX_XML or re.search(rb"<!\s*(DOCTYPE|ENTITY)", markup.replace(b"\x00", b""), re.I):
            raise ValueError("Unsupported XML")
        root = ElementTree.fromstring(markup)
        if root.tag != WORD_NS + "document":
            raise ValueError("Invalid Word document")
        paragraphs = ("".join(node.text or "" for node in paragraph.iter(WORD_NS + "t"))
                      for paragraph in root.iter(WORD_NS + "p"))
        return "\n".join(paragraphs)[:MAX_TEXT]
    return ""


HEADINGS = {
    "skills": "skills", "technical skills": "skills", "professional skills": "skills", "core skills": "skills",
    "education": "education", "qualifications": "education", "academic qualifications": "education",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "employment history": "experience",
    "summary": None, "profile": None, "objective": None, "projects": None, "certifications": None,
    "references": None, "languages": None, "interests": None, "achievements": None, "contact": None,
}


def extract_information(text: str) -> ResumeInformation:
    lines = [line.strip(" \t•") for line in text.splitlines() if line.strip()]
    email = None
    for match in EMAIL_PATTERN.finditer(text):
        try:
            email = TypeAdapter(EmailStr).validate_python(match.group().casefold())
            break
        except ValidationError:
            continue
    phone = None
    for line in lines:
        if re.search(r"\b(?:phone|mobile|telephone|tel)\b", line, re.I):
            phone = next((match.group() for match in PHONE_PATTERN.finditer(line) if phone_key(match.group())), None)
            if phone:
                break
    if not phone:
        # An unlabeled date range or short identifier is not sufficient
        # evidence of a phone number. Look for a longer contact-style number
        # near the top of the document instead.
        for line in lines[:12]:
            phone = next((match.group() for match in PHONE_PATTERN.finditer(line)
                          if len(phone_key(match.group()) or "") >= 10 or
                          (match.group().startswith("+") and phone_key(match.group()))), None)
            if phone:
                break
    name = None
    sections = {"skills": [], "education": [], "experience": []}
    current = None
    for line in lines:
        label, separator, value = line.partition(":")
        label = label.strip().casefold()
        if label == "name" and separator and value.strip():
            name = value.strip()[:300]
        elif label in HEADINGS and (separator or line.casefold() == label):
            current = HEADINGS[label]
            if current and value.strip():
                sections[current].append(value.strip())
        elif current:
            sections[current].append(line)

    if not name and lines:
        first = lines[0]
        if (2 <= len(first.split()) <= 5 and len(first) <= 100 and
                all(character.isalpha() or character in " .'-" for character in first) and
                first.casefold() not in HEADINGS and first.casefold() not in {"curriculum vitae", "resume", "résumé"}):
            name = first

    skill_list = {}
    for skill in re.split(r"[,;|\n•]+", "\n".join(sections["skills"])):
        skill = skill.strip(" -\t")
        if skill and len(skill) <= 300:
            skill_list.setdefault(skill.casefold(), skill)
    years = re.search(r"\b(\d{1,2}(?:\.\d{1,2})?)\s*\+?\s*(?:years?|yrs?)\b", "\n".join(sections["experience"]), re.I)
    return ResumeInformation(name=name, email=email, phone=phone,
        skills=list(skill_list.values())[:100], education="\n".join(sections["education"])[:20_000] or None,
        experience="\n".join(sections["experience"])[:20_000] or None,
        yearsExperience=years.group(1) if years else None)


def parse_resume(content: bytes, media: str) -> dict:
    if media not in {PDF, DOCX}:
        result = ResumeParsing(status="Unsupported", message="Automatic extraction supports PDF and DOCX.")
    else:
        try:
            text = extract_text(content, media)
            result = (ResumeParsing(status="Parsed", extracted=extract_information(text)) if text.strip() else
                      ResumeParsing(status="Unreadable", message="No readable text was found. Scanned or encrypted files may require manual review."))
        except Exception:
            # Documents are untrusted. Parsing failure must never reject an
            # otherwise accepted upload or expose document content in errors.
            result = ResumeParsing(status="Failed", message="Text extraction failed. You can enter the information manually.")
    return result.model_dump(mode="json")


def reviewed_parsing(previous, information: ResumeInformation, reviewed_at: datetime) -> dict:
    result = ResumeParsing.model_validate(previous or {})
    return result.model_copy(update={"reviewed": information, "reviewedAt": reviewed_at}).model_dump(mode="json")
