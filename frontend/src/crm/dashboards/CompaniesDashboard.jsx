import React from "react";
import RecordDashboard from "../RecordDashboard";

const fields = [
  ["name", "Company name"],
  ["industry", "Industry"],
  ["website", "Website", "url"],
  ["logoUrl", "Logo URL", "url"],
  ["email", "Email", "email"], ["phone", "Phone", "tel"],
  ["location", "Location"],
  ["owner", "Account owner"],
  ["status", "Status", ["Prospect", "Active", "Inactive"]],
  ["size", "Company size"], ["address", "Address", "textarea"],
  ["notes", "Notes", "textarea"],
];

export default function CompaniesDashboard() {
  return <RecordDashboard collection="companies" title="Companies" description="Client companies and hiring accounts" fields={fields} />;
}
