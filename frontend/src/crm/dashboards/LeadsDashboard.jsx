import React from "react";
import RecordDashboard from "../RecordDashboard";

const fields = [
  ["name", "Lead name"],
  ["companyId", "Company", "companies"],
  ["contactId", "Contact", "contacts"],
  ["owner", "Assigned BDE"],
  ["source", "Lead source", ["Website", "LinkedIn", "Referral", "Cold Call", "Paid Ads", "Email Campaign", "Other"]],
  ["stage", "Stage", ["New", "Contacted", "Qualified", "Demo Scheduled", "Disqualified"]],
  ["priority", "Priority", ["Hot", "Warm", "Cold"]],
  ["lastContact", "Last contact", "date"],
  ["followUp", "Next follow-up", "date"],
  ["companyName", "New company name"], ["industry", "Industry"], ["location", "City"],
  ["contactName", "Contact person"], ["jobTitle", "Job title"], ["email", "Work email", "email"],
  ["phone", "Phone", "tel"], ["openings", "Estimated openings", "openings"], ["timeline", "Hiring timeline"],
  ["disqualificationReason", "Disqualification reason"],
  ["notes", "Notes", "textarea"],
];

export default function LeadsDashboard() {
  return <RecordDashboard collection="leads" title="Leads" description="Prospects and next follow-ups" fields={fields} />;
}
