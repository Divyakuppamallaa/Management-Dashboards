export const dealStages = ["Discovery", "Qualified", "Proposal Sent", "Negotiation", "Won", "Lost"];
export const leadSources = ["Website", "LinkedIn", "Referral", "Cold Call", "Paid Ads", "Email Campaign", "Other"];
export const followupGroups = ["Overdue", "Today", "Upcoming", "Unscheduled"];
export function followupGroup(row, date) {
  if (row.status === "Done") return null;
  return !row.dueDate ? "Unscheduled" : row.dueDate < date ? "Overdue" : row.dueDate === date ? "Today" : "Upcoming";
}
export function summarize(rows, key, defaults, missing) {
  const counts = new Map(defaults.map(value => [value, 0]));
  for (const row of rows) {
    const value = row[key] || missing;
    counts.set(value, (counts.get(value) || 0) + 1);
  }
  return [...counts];
}
