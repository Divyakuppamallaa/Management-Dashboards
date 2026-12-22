import React from "react";
import RecordDashboard from "../RecordDashboard";

const fields = [
  ["name", "Full name"],
  ["companyId", "Company", "companies"],
  ["role", "Designation"],
  ["email", "Email", "email"],
  ["phone", "Phone", "tel"],
  ["preferredChannel", "Preferred channel", ["Email", "Phone", "LinkedIn"]],
  ["department", "Department"], ["linkedin", "LinkedIn URL", "url"],
  ["primary", "Primary contact", ["Yes", "No"]], ["decisionMaker", "Decision maker", ["Yes", "No"]],
  ["status", "Status", ["Active", "Inactive"]],
  ["notes", "Notes", "textarea"],
];

export default function ContactsDashboard() {
  return <RecordDashboard collection="contacts" title="Contacts" description="Hiring managers and client contacts" fields={fields} />;
}
