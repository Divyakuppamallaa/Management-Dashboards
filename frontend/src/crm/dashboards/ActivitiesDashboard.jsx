import React from "react";
import RecordDashboard from "../RecordDashboard";

const fields = [
  ["name", "Subject"],
  ["companyId", "Company", "companies"],
  ["contactId", "Contact", "contacts"],
  ["leadId", "Lead", "leads"],
  ["dealId", "Deal", "deals"],
  ["kind", "Interaction type", ["Call", "Email", "LinkedIn", "Meeting", "Demo", "Task", "Recruitment"]],
  ["dueDate", "Due date", "date"],
  ["owner", "Assigned to"],
  ["status", "Status", ["Open", "In Progress", "Done"]],
  ["dueTime", "Due time", "time"], ["priority", "Priority", ["High", "Normal", "Low"]],
  ["reminder", "Reminder date", "date"], ["outcome", "Outcome"],
  ["notes", "Notes", "textarea"],
];

export default function ActivitiesDashboard() {
  return <RecordDashboard collection="activities" title="Activities & Tasks" description="Calls, meetings and follow-up tasks" fields={fields} />;
}
