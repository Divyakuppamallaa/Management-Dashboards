import { Link, useSearchParams } from "react-router-dom";
import { atsRoles, useAuth } from "../../session";
import { useCrm } from "../crmContext";
import { RefreshRecords, Status } from "../ui";
import { progress } from "../format";

export default function AtsLinkedJobs() {
  const { records } = useCrm();
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const jobs = Array.isArray(records.jobs) ? records.jobs : [];
  const companies = Array.isArray(records.companies) ? records.companies : [];
  const job = jobs.find(row => row.id === params.get("job"));
  const companyName = id => companies.find(row => row.id === id)?.name || "Client company";
  const stats = job && progress(job);
  return <>
    <header className="crm-heading"><div><h1>Linked Jobs</h1><p>Track ATS hiring progress for approved client requirements.</p></div>
      <div className="crm-actions"><RefreshRecords /><Link className="crm-button" to="/crm/requirements">Hiring requirements</Link></div>
    </header>
    {params.has("job") && !job && <p className="crm-feedback" role="status">This linked job is unavailable.</p>}
    {job ? <>
      <section className="crm-panel crm-editor">
        <div className="crm-panel-head"><div><h2>{job.name || "Untitled job"}</h2><small>ATS job ID: {job.id || "Unavailable"}</small><p>{[companyName(job.companyId), job.department, job.location].filter(Boolean).join(" · ")}</p></div>
          <button className="crm-secondary" onClick={() => setParams({})}>All linked jobs</button></div>
        {job.description && <p>{job.description}</p>}
        <div className="crm-actions"><Status value={job.status} />
          {atsRoles.includes(user.role) && <Link className="crm-button" to={`/ats/jobs?record=${job.id}`}>Open in ATS</Link>}
        </div>
      </section>
      <div className="crm-metrics">{[
        ["Total openings", stats.totalOpenings],
        ["Filled openings", stats.filledOpenings],
        ["Remaining openings", stats.remainingOpenings],
        ["Applications", stats.applicants],
        ["Interviews", stats.interviews],
        ["Offers", stats.offers],
        ["Hired", stats.hired],
      ].map(([label, value]) =>
        <article className="crm-panel crm-metric" key={label}><span>{label}</span><strong>{value}</strong></article>)}</div>
    </> : <div className="crm-table-wrap"><table><thead><tr>
      <th>Job title and ID</th><th>Company</th><th>Recruiter</th><th>Status</th>
      <th>Total openings</th><th>Filled openings</th><th>Remaining openings</th>
      <th>Applications</th><th>Interviews</th><th>Offers</th><th>Hired</th>
    </tr></thead>
      <tbody>{jobs.map(row => {
        const rowStats = progress(row);
        return <tr key={row.id}><td><button className="crm-text-button" onClick={() => setParams({ job: row.id })}>{row.name || "Untitled job"}</button><br /><small>ATS job ID: {row.id || "Unavailable"}</small></td>
          <td>{companyName(row.companyId)}</td><td>{row.owner || "Unassigned"}</td><td><Status value={row.status} /></td>
          <td>{rowStats.totalOpenings}</td><td>{rowStats.filledOpenings}</td><td>{rowStats.remainingOpenings}</td>
          <td>{rowStats.applicants}</td><td>{rowStats.interviews}</td><td>{rowStats.offers}</td><td>{rowStats.hired}</td></tr>;
      })}
        {!jobs.length && <tr><td colSpan={11}>Create a job from an approved hiring requirement to see it here.</td></tr>}</tbody></table></div>}
  </>;
}
