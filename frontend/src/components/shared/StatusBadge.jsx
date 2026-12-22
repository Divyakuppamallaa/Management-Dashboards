import "./shared.css";

const tones = {
  Active: "green",
  Won: "green",
  Done: "green",
  Approved: "green",
  Hired: "green",
  Converted: "green",

  "Sent to ATS": "blue",
  Qualified: "blue",
  Contacted: "blue",
  Interview: "blue",
  New: "blue",
  "Proposal Sent": "blue",

  "Pending Approval": "amber",
  Warm: "amber",
  "On Hold": "amber",
  Negotiation: "amber",
  Offer: "amber",

  Lost: "red",
  Hot: "red",
  Cancelled: "red",
  Disqualified: "red",
  Rejected: "red",
};

const validTones = [
  "green",
  "blue",
  "amber",
  "red",
  "violet",
  "neutral",
];

export function StatusBadge({ value, tone }) {
  const resolvedTone = tone ??
    (Object.hasOwn(tones, value) ? tones[value] : "neutral");

  const safeTone = validTones.includes(resolvedTone)
    ? resolvedTone
    : "neutral";

  return (
    <span className={`hf-status-badge hf-tone-${safeTone}`}>
      {value || "\u2014"}
    </span>
  );
}

export default StatusBadge;
