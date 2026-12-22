import React from "react";
import RecordDashboard from "../RecordDashboard";

const fields = [
  ["name", "Deal name"],
  ["companyId", "Company", "companies"],
  ["leadId", "Source lead", "leads"],
  ["owner", "Deal owner"],
  ["amount", "Deal value (INR)", "money"],
  ["probability", "Win probability (%)", "percent"],
  ["closeDate", "Expected close", "date"],
  ["stage", "Stage", ["Discovery", "Qualified", "Proposal Sent", "Negotiation", "Won", "Lost"]],
  ["proposal", "Proposal URL", "url"],
  ["lostReason", "Lost reason", ["High Price", "Competitor Selected", "Feature Gap", "Budget Issues", "No Response", "Other"]],
  ["contactId", "Primary contact", "contacts"], ["feeModel", "Fee model", ["Fixed fee", "Percentage", "Retainer"]],
  ["agreedAmount", "Agreed value (INR)", "money"], ["actualCloseDate", "Actual close date", "date"], ["nextAction", "Next action"],
  ["source", "Source"],
  ["notes", "Notes", "textarea"],
];

export default function DealsDashboard() {
  return <RecordDashboard collection="deals" title="Deals & Pipeline" description="Commercial pipeline and hiring agreements" fields={fields} board />;
}
