export const stages = ["Applied", "Screening", "Interview", "Offer", "Hired", "Rejected", "Withdrawn"];
const jobStates = ["Draft", "Active", "On Hold", "Closed"];
const interviewStates = ["Scheduled", "Completed", "Cancelled", "In Progress", "Rescheduled"];
const referralStates = ["Submitted", "Reviewed", "Accepted", "Declined"];
const name = { name: "name", label: "Name", required: true };
const notes = { name: "notes", label: "Notes", type: "textarea" };
const job = { name: "jobId", label: "Job", source: "jobs", required: true, locked: true };

export const candidates = {
  path: "candidates", collectionSlash: true, title: "Candidates", singular: "candidate",
  description: "Manage candidate profiles, talent pool and job matching.",
  statuses: ["Active", "On hold", "Inactive"],
  columns: [["name", "Candidate"], ["match", "Match"], ["candidateStatus", "Status"], ["availability", "Availability"],
    ["skills", "Skills"], ["experience", "Experience"], ["hasResume", "Resume / doc"], ["potentialDuplicates", "Duplicates"],
    ["talentCategory", "Talent category"], ["contact", "Contact"]],
  fields: [name, { name: "email", label: "Email", type: "email" }, { name: "phone", label: "Phone", type: "tel" },
    { name: "location", label: "Location" }, { name: "profileUrl", label: "Profile URL", type: "url" },
    { name: "skills", label: "Skills", type: "textarea" }, { name: "qualification", label: "Qualification" },
    { name: "institution", label: "Institution" }, { name: "graduationYear", label: "Graduation year", type: "number", min: 1950, max: 2100 },
    { name: "experience", label: "Years of experience", type: "number", min: 0, max: 100, step: 0.01 },
    { name: "employmentStatus", label: "Employment status" }, { name: "portfolioUrl", label: "Portfolio URL", type: "url" },
    { name: "summary", label: "Professional summary", type: "textarea" },
    { name: "educationDetails", label: "Education details", type: "textarea" },
    { name: "workExperience", label: "Work experience", type: "textarea" },
    { name: "availability", label: "Availability", options: ["Available", "Notice period", "Not available"] },
    { name: "candidateStatus", label: "Candidate status", options: ["Active", "On hold", "Inactive"], default: "Active", required: true },
    { name: "talentCategory", label: "Talent category" },
    { name: "contactId", label: "Verified CRM contact", lookup: "/api/contacts/", adminOnly: true }, notes],
};

export const jobs = {
  path: "jobs", collectionSlash: true, title: "Jobs", singular: "job", statuses: jobStates,
  description: "Manage job postings, assigned users and openings.",
  columns: [["name", "Job title"], ["companyId", "Company"], ["department", "Department"], ["openings", "Openings"], ["status", "Status"]],
  fields: [{ ...name, label: "Job title" }, { name: "companyId", label: "Company", source: "companies", required: true, locked: true },
    { name: "department", label: "Department" }, { name: "location", label: "Location" },
    { name: "openings", label: "Openings", type: "number", min: 1, max: 10000, required: true, default: "1" },
    { name: "status", label: "Status", options: jobStates, default: "Draft", required: true },
    { name: "employment", label: "Employment type", options: ["Full-time", "Part-time", "Contract", "Internship"] },
    { name: "workMode", label: "Work mode", options: ["On-site", "Hybrid", "Remote"] },
    { name: "managerId", label: "Hiring manager", source: "users", roles: ["SUPER_ADMIN", "ADMIN", "HIRING_MANAGER"] },
    { name: "recruiterId", label: "Recruiter", source: "users", roles: ["SUPER_ADMIN", "ADMIN", "RECRUITER"] },
    { name: "description", label: "Job description", type: "textarea" }, { name: "skills", label: "Skills", type: "textarea" },
    { name: "qualification", label: "Required qualification" }, { name: "deadline", label: "Public application deadline (UTC)", type: "date" },
    { name: "experienceMin", label: "Minimum experience (years)", type: "number", min: 0, max: 100, step: 0.01 },
    { name: "experienceMax", label: "Maximum experience (years)", type: "number", min: 0, max: 100, step: 0.01 },
    { name: "internalOnly", label: "Internal-only job", type: "checkbox" }, notes],
};

export const applications = {
  path: "applications", title: "Applications", singular: "application", statuses: stages,
  description: "Link candidates to active jobs and track every stage change.",
  columns: [["name", "Candidate"], ["jobId", "Job"], ["stage", "Stage"], ["furthestStage", "Furthest stage"], ["source", "Source"]],
  fields: [{ name: "candidateId", label: "Candidate", lookup: "/api/ats/candidates/", required: true }, job, notes],
  editFields: [notes],
};

export const interviews = {
  path: "interviews", collectionSlash: true, title: "Interviews", singular: "interview", statuses: interviewStates,
  description: "Schedule interviews, check conflicts and record feedback.",
  columns: [["name", "Interview"], ["startsAt", "Start"], ["endsAt", "End"], ["interviewerId", "Interviewer"], ["mode", "Format"], ["status", "Status"]],
  fields: [{ name: "applicationId", label: "Application", lookup: "/api/ats/applications", required: true, locked: true },
    { name: "interviewerId", label: "Interviewer", source: "users", required: true },
    { name: "startsAt", label: "Starts", type: "datetime-local", required: true },
    { name: "endsAt", label: "Ends", type: "datetime-local", required: true },
    { name: "mode", label: "Format", options: ["Video", "Phone", "On-site"], required: true, default: "Video" },
    { name: "location", label: "Location or meeting link" }, { name: "interviewType", label: "Interview type" },
    { name: "candidateInstructions", label: "Instructions shared with the candidate", type: "textarea" },
    { name: "allowCandidateChanges", label: "Allow candidate to cancel or request rescheduling before the start", type: "checkbox" },
    { name: "status", label: "Status", options: interviewStates, required: true, default: "Scheduled" }, notes],
};

export const referrals = {
  path: "referrals", collectionSlash: true, title: "Referrals", singular: "referral", statuses: referralStates,
  description: "Review referrals and turn accepted referrals into applications.",
  columns: [["name", "Candidate"], ["email", "Email"], ["jobId", "Job"], ["status", "Status"]],
  fields: [name, { name: "email", label: "Candidate email", type: "email", required: true, locked: true }, job,
    { name: "status", label: "Status", options: referralStates, required: true, default: "Submitted" }, notes],
};
