import RecordDashboard from "../RecordDashboard";

const fields = [
  ["name", "Job title"], ["companyId", "Company", "companies"], ["dealId", "Related deal", "deals"],
  ["contactId", "Hiring manager", "contacts"], ["department", "Department"], ["openings", "Openings", "openings"],
  ["location", "Location"], ["employment", "Employment type", ["Full-time", "Part-time", "Contract", "Internship"]],
  ["workMode", "Work mode", ["On-site", "Hybrid", "Remote"]], ["priority", "Priority", ["High", "Normal", "Low"]],
  ["owner", "Assigned recruiter"], ["targetDate", "Target joining date", "date"],
  ["experienceMin", "Min. experience (years)", "years"], ["experienceMax", "Max. experience (years)", "years"],
  ["salaryMin", "Min. salary (INR)", "money"], ["salaryMax", "Max. salary (INR)", "money"],
  ["qualification", "Qualification"], ["noticePeriod", "Notice period"], ["skills", "Required skills", "textarea"],
  ["preferredSkills", "Preferred skills", "textarea"], ["description", "Job description", "textarea"],
];

export default function RequirementsDashboard() {
  return <RecordDashboard collection="requirements" title="Hiring Requirements" description="Approve client vacancies and turn them into ATS jobs." fields={fields} />;
}
