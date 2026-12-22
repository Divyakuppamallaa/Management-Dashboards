from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StringConstraints, WithJsonSchema


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)]
Id = Annotated[str, AfterValidator(lambda value: str(UUID(value))), WithJsonSchema({"type": "string", "format": "uuid"})]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Years = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
Openings = Annotated[int, Field(ge=1, le=10_000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Named(Input):
    name: Name
    notes: Long | None = None


class Company(Named):
    industry: Short | None = None
    website: HttpUrl | None = None
    logoUrl: HttpUrl | None = None
    email: EmailStr | None = None
    phone: Short | None = None
    location: Short | None = None
    owner: Short | None = None
    status: Literal["Prospect", "Active", "Inactive"] = "Active"
    size: Short | None = None
    address: Long | None = None


class Contact(Named):
    companyId: Id
    role: Short | None = None
    email: EmailStr | None = None
    phone: Short | None = None
    preferredChannel: Literal["Email", "Phone", "LinkedIn"] | None = None
    department: Short | None = None
    linkedin: HttpUrl | None = None
    primary: Literal["Yes", "No"] | None = None
    decisionMaker: Literal["Yes", "No"] | None = None
    status: Literal["Active", "Inactive"] = "Active"


class Lead(Named):
    companyId: Id | None = None
    contactId: Id | None = None
    owner: Short | None = None
    source: Short | None = None
    stage: Literal["New", "Contacted", "Qualified", "Demo Scheduled", "Disqualified", "Converted"] = "New"
    priority: Literal["Hot", "Warm", "Cold"] | None = None
    lastContact: date | None = None
    followUp: date | None = None
    companyName: Name | None = None
    industry: Short | None = None
    location: Short | None = None
    contactName: Name | None = None
    jobTitle: Short | None = None
    email: EmailStr | None = None
    phone: Short | None = None
    openings: Openings | None = None
    timeline: Short | None = None
    disqualificationReason: Short | None = None


class LeadConversion(Input):
    companyId: Id | None = None
    contactId: Id | None = None


class Deal(Named):
    companyId: Id
    leadId: Id | None = None
    contactId: Id | None = None
    owner: Short | None = None
    amount: Money | None = None
    probability: Annotated[int, Field(ge=0, le=100)] | None = None
    closeDate: date | None = None
    stage: Literal["Discovery", "Qualified", "Proposal Sent", "Negotiation", "Won", "Lost"] = "Discovery"
    proposal: HttpUrl | None = None
    lostReason: Short | None = None
    feeModel: Short | None = None
    agreedAmount: Money | None = None
    actualCloseDate: date | None = None
    nextAction: Short | None = None
    source: Short | None = None


class Activity(Named):
    companyId: Id
    leadId: Id | None = None
    contactId: Id | None = None
    dealId: Id | None = None
    owner: Short | None = None
    kind: Literal["Call", "Email", "LinkedIn", "Meeting", "Demo", "Task", "Recruitment"] = "Call"
    status: Literal["Open", "In Progress", "Done"] = "Open"
    dueDate: date | None = None
    dueTime: Short | None = None
    priority: Literal["High", "Normal", "Low"] | None = None
    reminder: date | None = None
    outcome: Short | None = None


Employment = Literal["Full-time", "Part-time", "Contract", "Internship"]
WorkMode = Literal["On-site", "Hybrid", "Remote"]
RequirementStatus = Literal["Draft", "Pending Approval", "Approved", "On Hold", "Cancelled", "Sent to ATS"]


class Requirement(Named):
    companyId: Id
    dealId: Id | None = None
    contactId: Id | None = None
    department: Short = Field(min_length=1)
    openings: Openings = 1
    location: Short | None = None
    employment: Employment | None = None
    workMode: WorkMode | None = None
    priority: Literal["High", "Normal", "Low"] | None = None
    owner: Short = Field(min_length=1)
    targetDate: date | None = None
    experienceMin: Years | None = None
    experienceMax: Years | None = None
    salaryMin: Money | None = None
    salaryMax: Money | None = None
    qualification: Short | None = None
    noticePeriod: Short | None = None
    skills: Long | None = None
    preferredSkills: Long | None = None
    description: Long = Field(min_length=1)


class RequirementMove(Input):
    status: RequirementStatus


class WorkspaceSettings(Input):
    owner: Name
    monthlyTarget: Money


class CandidateProfile(Input):
    name: Name
    phone: Short | None = None
    location: Short | None = None
    skills: Long | None = None
    profileUrl: HttpUrl | None = None
    qualification: Short | None = None
    institution: Short | None = None
    graduationYear: Annotated[int, Field(ge=1950, le=2100)] | None = None
    experience: Years | None = None
    employmentStatus: Short | None = None
    portfolioUrl: HttpUrl | None = None
    summary: Long | None = None
    educationDetails: Long | None = None
    workExperience: Long | None = None
    availability: Literal["Available", "Notice period", "Not available"] | None = None


class Candidate(CandidateProfile):
    email: EmailStr | None = None
    notes: Long | None = None
    contactId: Id | None = None
    candidateStatus: Literal["Active", "On hold", "Inactive"] = "Active"
    talentCategory: Short | None = None


class Job(Named):
    companyId: Id
    department: Short | None = None
    location: Short | None = None
    description: Long | None = None
    skills: Long | None = None
    employment: Employment | None = None
    workMode: WorkMode | None = None
    openings: Openings = 1
    status: Literal["Draft", "Active", "On Hold", "Closed"] = "Draft"
    managerId: Id | None = None
    recruiterId: Id | None = None
    owner: Short | None = None
    qualification: Short | None = None
    experienceMin: Years | None = None
    experienceMax: Years | None = None
    deadline: date | None = None
    internalOnly: bool = False


Stage = Literal["Applied", "Screening", "Interview", "Offer", "Hired", "Rejected", "Withdrawn"]
stage_order = ["Applied", "Screening", "Interview", "Offer", "Hired"]


class ApplicationCreate(Input):
    candidateId: Id
    jobId: Id
    notes: Long | None = None


class ApplicationMove(Input):
    stage: Literal["Applied", "Screening", "Interview", "Offer", "Hired", "Rejected"]


class ApplicationNotes(Input):
    notes: Long | None


class ApplicationView(ApplicationCreate):
    id: Id
    createdAt: datetime
    updatedAt: datetime
    name: str
    stage: Stage
    furthestStage: Stage
    source: str | None = None
    resumeId: Id | None = None
    coverLetter: Long | None = None
    consentAt: datetime | None = None


class Interview(Input):
    applicationId: Id
    interviewerId: Id
    startsAt: AwareDatetime
    endsAt: AwareDatetime
    mode: Literal["Video", "Phone", "On-site"] = "Video"
    location: Short | None = None
    notes: Long | None = None
    status: Literal["Scheduled", "Completed", "Cancelled", "In Progress", "Rescheduled"] = "Scheduled"
    feedback: Long | None = None
    candidateInstructions: Long | None = None
    interviewType: Short | None = None
    allowCandidateChanges: bool = False
    candidateRescheduleRequested: bool = False


class Referral(Named):
    jobId: Id
    email: EmailStr
    status: Literal["Submitted", "Reviewed", "Accepted", "Declined"] = "Submitted"
