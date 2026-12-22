import { useState } from "react";
import { Link } from "react-router-dom";
import { useData } from "../hooks";
import { Status } from "../crm/ui";

export default function JobWorkspace({ job, recruiter }) {
  const [openedAt] = useState(Date.now);
  const query = new URLSearchParams({ job_id: job.id, limit: "5" });
  const applicants = useData(`/api/ats/applications?${query}`);
  const opened = Date.parse(job.createdAt);
  const days = job.status === "Active" && Number.isFinite(opened)
    ? Math.max(0, Math.floor((openedAt - opened) / 86400000))
    : null;

  return <section className="ats-history">
    <h3>Job workspace</h3>
    <dl className="crm-details">
      <div><dt>Recruiter</dt><dd>{recruiter}</dd></div>
      <div><dt>Job status</dt><dd><Status value={job.status} /></dd></div>
      {days !== null && <div><dt>Days since job creation</dt><dd>{days}</dd></div>}
      {applicants.data && <div><dt>Applicants</dt><dd>{applicants.data.total}</dd></div>}
    </dl>
    {applicants.loading && <p role="status">Loading applicants…</p>}
    {applicants.error && <div role="alert">
      <p>Unable to load applicants.</p>
      <button type="button" className="crm-secondary" onClick={applicants.reload}>Retry</button>
    </div>}
    {applicants.data && !applicants.error && (
      applicants.data.items.length ? <ul>
        {applicants.data.items.map(row => <li key={row.id}>
          <Link to={`/ats/applications?job=${job.id}&application=${row.id}`}>{row.name}</Link>
          {" · "}<Status value={row.stage} />
        </li>)}
      </ul> : <p>No applicants for this job yet.</p>
    )}
  </section>;
}
