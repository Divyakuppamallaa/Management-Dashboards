import { useState } from "react";
import { Link } from "react-router-dom";
import { useData } from "../hooks";
import { LoadingState, ErrorState, EmptyState, Pagination } from "../components/shared";
import { Status } from "../crm/ui";
import { formatAtsDate } from "./hrState";

const profileDetails = [
  ["location", "Location"], ["employmentStatus", "Employment status"], ["qualification", "Qualification"],
  ["institution", "Institution"], ["graduationYear", "Graduation year"], ["educationDetails", "Education details"],
  ["workExperience", "Work experience"], ["summary", "Professional summary"], ["profileUrl", "Professional profile"],
  ["portfolioUrl", "Portfolio"],
];

export default function CandidateDetails({ candidate, jobs, job, setJob, user }) {
  const [page, setPage] = useState(1);
  const history = useData(`/api/ats/applications?${new URLSearchParams({ candidate_id: candidate.id, page, limit: 5 })}`);
  const duplicates = useData(`/api/ats/candidates/${candidate.id}/duplicates`);
  const match = useData(job ? `/api/ats/candidates/${candidate.id}/match/${job}` : null);
  return <>
    <section className="ats-history"><h3>Professional profile</h3><dl className="crm-details">
      {profileDetails.map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{candidate[key] ?? "—"}</dd></div>)}
    </dl></section>
    <section className="ats-history"><h3>Potential duplicates</h3>
      {duplicates.loading && <LoadingState compact />}
      {duplicates.error && <ErrorState compact message={duplicates.error.message} onRetry={duplicates.reload} />}
      {duplicates.data && (duplicates.data.length ? <><p className="ats-help">These profiles have a matching normalized phone number. Review their identities before making changes.</p>
        <ul>{duplicates.data.map(item => <li key={item.id}><Link to={`/ats/candidates?record=${item.id}`}>{item.name}</Link> · {item.reason}</li>)}</ul></>
        : <p className="ats-help">No potential phone duplicates found.</p>)}
    </section>
    <section className="ats-history"><h3>Candidate–job match</h3>
      <label className="hf-filter-field">Compare with job<select value={job} onChange={event => setJob(event.target.value)}>
        <option value="">Select a job</option>{jobs.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      {match.loading && <LoadingState compact />}{match.error && <ErrorState compact message={match.error.message} onRetry={match.reload} />}
      {match.data && (match.data.score == null ? <p className="ats-help">This job has no configured matching criteria.</p> : <>
        <p><strong>{match.data.score}% match</strong> · {match.data.meetsThreshold ? "Meets" : "Below"} {match.data.threshold}% review threshold</p>
        <p className="ats-help">Profile-based advisory score. Review the candidate and any equivalent qualifications before making a decision.</p>
        <dl className="crm-details"><div><dt>Matched skills</dt><dd>{match.data.matchedSkills.join(", ") || "—"}</dd></div>
          <div><dt>Missing skills</dt><dd>{match.data.missingSkills.join(", ") || "—"}</dd></div>
          <div><dt>Matched preferred skills</dt><dd>{match.data.matchedPreferredSkills.join(", ") || "—"}</dd></div>
          <div><dt>Missing preferred skills</dt><dd>{match.data.missingPreferredSkills.join(", ") || "—"}</dd></div></dl>
        <ul>{match.data.factors.map(factor => <li key={factor.criterion}>{factor.criterion} · {Math.round(factor.earnedPercent)}% earned · weight {factor.weight}. {factor.explanation}</li>)}</ul>
      </>)}
    </section>
    <section className="ats-history"><h3>Application history</h3>
      {history.loading && <LoadingState compact />}{history.error && <ErrorState compact message={history.error.message} onRetry={history.reload} />}
      {history.data && (history.data.items.length ? <><div className="crm-table-wrap"><table>
        <thead><tr><th>Job</th><th>Stage</th><th>Applied</th><th>Resume</th></tr></thead><tbody>{history.data.items.map(item => <tr key={item.id}>
          <td><Link to={`/ats/applications?application=${item.id}`}>{jobs.find(job => job.id === item.jobId)?.name ?? "View application"}</Link></td>
          <td><Status value={item.stage} /></td><td>{formatAtsDate(item.createdAt, user)}</td><td>{item.resumeId ? "Submitted" : "—"}</td>
        </tr>)}</tbody></table></div><Pagination page={page} totalPages={Math.max(1, Math.ceil(history.data.total / history.data.pageSize))}
          onPageChange={setPage} total={history.data.total} pageSize={history.data.pageSize} itemLabel="applications" label="Application history pages" />
      </> : <EmptyState compact title="No application history" />)}
    </section>
  </>;
}
