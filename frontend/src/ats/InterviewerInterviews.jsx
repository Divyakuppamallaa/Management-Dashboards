import { FilterBar } from "../components/shared/FilterBar";
import { EmptyState } from "../components/shared/EmptyState";
import { StatusBadge } from "../components/shared/StatusBadge";
import { Pagination } from "../components/shared/Pagination";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Feedback } from "../Auth";
import CandidateButton from "../candidate/CandidateButton";
import { DataState } from "../candidate/Careers";
import { formValues, useAction, useData } from "../hooks";
import { useAuth } from "../session";
import { formatAtsDate } from "./hrState";
import "./interviewer.css";

const root = "/api/ats/interviewer/interviews";
const statuses = ["Scheduled", "In Progress", "Completed", "Cancelled", "Rescheduled"];
const ratings = ["Strong Hire", "Hire", "Hold", "Reject"];
const fields = [["technical", "Technical knowledge"], ["communication", "Communication skills"],
  ["problemSolving", "Problem-solving skills"], ["practical", "Practical knowledge"],
  ["roleSkills", "Role-specific skills"], ["overall", "Overall performance"]];

export function SubmittedEvaluation({ evaluation }) {
  return <section className="ats-history"><h3>Submitted evaluation</h3>
    <dl className="crm-details">{fields.map(([field, label]) =>
      <div key={field}><dt>{label}</dt><dd>{evaluation[field]}</dd></div>)}</dl>
    {evaluation.comments && <p className="ats-record-copy">{evaluation.comments}</p>}
  </section>;
}

function calendarDay(value, timezone) {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(new Date(value));
  const { year, month, day } = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return [year, month, day].join("-");
}

function calendarRange(value, period) {
  const date = new Date(value + "T00:00:00Z");
  const start = new Date(date);
  const end = new Date(date);
  if (period === "week") {
    start.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7);
    end.setTime(start.getTime());
    end.setUTCDate(start.getUTCDate() + 6);
  }
  if (period === "month") {
    start.setUTCDate(1);
    end.setUTCMonth(end.getUTCMonth() + 1, 0);
  }
  return [start.toISOString().slice(0, 10), end.toISOString().slice(0, 10)];
}

function meetingUrl(interview) {
  if (interview.mode !== "Video" || !["Scheduled", "In Progress", "Rescheduled"].includes(interview.status)
    || Date.parse(interview.endsAt) <= Date.now()) return null;
  try {
    const url = new URL(interview.location);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function hasSubmittedFeedback(interview, evaluation = interview.evaluation) {
  return evaluation?.submitted ?? Boolean(interview.feedback?.trim());
}

function feedbackStatus(interview) {
  if (hasSubmittedFeedback(interview)) return "Feedback submitted";
  if (interview.status === "Cancelled") return "Not required";
  return interview.evaluation ? "Draft saved · feedback pending" : "Feedback pending";
}

function InterviewStatus({ status }) {
  const tone = status === "Completed" ? "green" : status === "Cancelled" ? "neutral" : "blue";
  return <span className={`crm-status crm-tone-${tone}`}>{status}</span>;
}

function Evaluation({ interview, refresh }) {
  const action = useAction();
  const [saved, setSaved] = useState(interview.evaluation);
  const [success, setSuccess] = useState(Boolean(interview.evaluation || interview.feedback));
  const submitted = hasSubmittedFeedback(interview, saved);
  return <section className="ats-history">
    <h3>Interview feedback</h3>
    <Feedback notice={action.notice} />
    <form className="crm-form" onChange={() => setSuccess(false)} onSubmit={event => {
      event.preventDefault();
      const submit = event.nativeEvent.submitter?.value !== "draft";
      const body = { ...formValues(event.currentTarget), submitted: submit };
      action.run(async () => {
        const result = await api(root + "/" + interview.id + "/evaluation", { method: "PUT", body });
        setSaved(result.evaluation);
        setSuccess(true);
        refresh();
      });
    }}>
      {fields.map(([field, label]) => <label key={field}>{label}<select name={field}
        defaultValue={saved?.[field] ?? ""} disabled={submitted}>
        <option value="">Select rating</option>
        {ratings.map(rating => <option key={rating}>{rating}</option>)}
      </select></label>)}
      <label className="crm-wide">Additional comments<textarea name="comments" defaultValue={saved?.comments ?? interview.feedback ?? ""}
        maxLength={20000} rows={4} disabled={submitted} /></label>
      <div className="crm-actions crm-wide">
        {success ? <p className="interviewer-saved" role="status">✓ Interview feedback saved successfully.</p>
          : !submitted && <CandidateButton busy={action.busy} type="submit" value="submit">Save feedback</CandidateButton>}
        {!submitted && <CandidateButton variant="secondary" type="submit" value="draft" disabled={action.busy}>Save draft</CandidateButton>}
        {!submitted && success && <CandidateButton type="submit" value="submit" disabled={action.busy}>Submit feedback</CandidateButton>}
      </div>
    </form>
  </section>;
}

export default function InterviewerInterviews({ personal = false }) {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("newest");
  const [requestedPage, setPage] = useState(1);
  const [period, setPeriod] = useState("");
  const [selectedDay, setSelectedDay] = useState(() => calendarDay(new Date(), user.timezone));
  const [today] = useState(() => calendarDay(new Date(), user.timezone));
  const id = params.get("record");
  const [start, end] = period && selectedDay ? calendarRange(selectedDay, period) : [];
  const paramsForList = new URLSearchParams({ q, status, sort: period ? "oldest" : sort, page: requestedPage });
  if (start && end) { paramsForList.set("start", start); paramsForList.set("end", end); }
  const source = useData(root + "?" + paramsForList);
  const summary = useData(personal ? root + "/summary" : null);
  const detail = useData(id && root + "/" + id);
  const action = useAction();
  const current = detail.data;
  const total = source.data?.total ?? 0;
  const page = source.data?.page ?? requestedPage;
  const last = Math.ceil(total / 6);
  const pages = [...new Set([1, page - 1, page, page + 1, last])].filter(number => number >= 1 && number <= last);
  const time = value => formatAtsDate(value, user);
  function refresh() { source.reload(); detail.reload(); summary.reload(); }
  function choose(value) {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      if (value) next.set("record", value);
      else next.delete("record");
      return next;
    });
    if (value) window.scrollTo({ top: 0 });
  }
  const meeting = current && meetingUrl(current);
  const feedback = current && feedbackStatus(current);
  return <>
    <header className="crm-heading"><div><h1>{personal ? "My Interviews" : "Interviews"}</h1>
      <p>{personal ? "Review your assigned interviews and join meetings." : "Complete interviews and record evaluations."}</p></div>
      <CandidateButton variant="secondary" onClick={refresh} disabled={source.loading}>Refresh</CandidateButton></header>
    <Feedback notice={action.notice} />
    {personal && <DataState source={summary} loading="Loading interview summary…" />}
    {summary.data && <div className="interviewer-metrics">
      {[["upcoming", "Upcoming interviews"], ["completed", "Completed interviews"],
        ["pendingFeedback", "Pending feedback"], ["thisWeek", "Interviews this week"]].map(([key, title]) =>
        <article className="crm-panel" key={key}><span>{title}</span><strong>{summary.data[key]}</strong></article>)}
    </div>}
    <DataState source={detail} />
    {current && <section className="crm-panel">
      <div className="crm-panel-head"><div><h2>{current.candidateName}</h2><p>{current.jobTitle}</p></div>
        <CandidateButton variant="text" onClick={() => choose(null)}>Close details</CandidateButton></div>
      <dl className="crm-details">
        <div><dt>Start</dt><dd>{time(current.startsAt)}</dd></div><div><dt>End</dt><dd>{time(current.endsAt)}</dd></div>
        <div><dt>Duration</dt><dd>{Math.round((Date.parse(current.endsAt)-Date.parse(current.startsAt))/60000)} min</dd></div>
        <div><dt>Interviewer</dt><dd>{current.interviewerName}</dd></div><div><dt>Format</dt><dd>{current.mode}</dd></div>
        <div><dt>Interview status</dt><dd><InterviewStatus status={current.status} /></dd></div>
        <div><dt>Feedback status</dt><dd><span className={`crm-status crm-tone-${hasSubmittedFeedback(current) ? "green"
          : current.status === "Completed" ? "amber" : "neutral"}`}>{feedback}</span></dd></div>
      </dl>
      {current.interviewType && <p>{current.interviewType}</p>}
      {current.candidateInstructions && <p className="ats-record-copy">{current.candidateInstructions}</p>}
      {current.notes && <p className="ats-record-copy">{current.notes}</p>}
      {current.mode !== "Video" && current.location && <p>{current.location}</p>}
      <div className="crm-actions">
        {meeting ? <CandidateButton href={meeting} target="_blank" rel="noreferrer">Join meeting</CandidateButton>
          : current.mode === "Video" && <p>Meeting link unavailable for this interview.</p>}
        {!personal && ["Scheduled","In Progress","Rescheduled"].includes(current.status) && <CandidateButton busy={action.busy} onClick={() => {
          if (window.confirm("Mark this interview completed?")) action.run(async () => {
            await api(root + "/" + current.id + "/complete",{method:"POST"});
            refresh();
          });
        }}>Complete interview</CandidateButton>}
        {personal && <CandidateButton variant="secondary" to={"/ats/interviews?record=" + current.id}>Open interview management</CandidateButton>}
      </div>
      {!personal && current.status === "Completed" && <Evaluation key={current.id} interview={current} refresh={refresh} />}
    </section>}
    <FilterBar
      search={q}
      searchLabel="Search interviews"
      searchPlaceholder="Candidate, job title or interview ID"
      onSearchChange={value => {
        setQ(value);
        setPage(1);
      }}
      filters={[
        {
          name: "status",
          label: "Filter by status",
          value: status,
          onChange: value => {
            setStatus(value);
            setPage(1);
          },
          options: [
            { value: "", label: "All statuses" },
            ...statuses.map(value => ({
              value,
              label: value,
            })),
          ],
        },
        ...(!period ? [{
          name: "sort",
          label: "Sort interviews",
          value: sort,
          onChange: value => {
            setSort(value);
            setPage(1);
          },
          options: [
            { value: "newest", label: "Newest first" },
            { value: "oldest", label: "Oldest first" },
            { value: "name", label: "Name A-Z" },
            { value: "-name", label: "Name Z-A" },
          ],
        }] : []),
        {
          name: "period",
          label: "Schedule view",
          value: period,
          onChange: value => {
            setPeriod(value);
            setPage(1);
          },
          options: [
            { value: "", label: "Table" },
            { value: "day", label: "Calendar day" },
            { value: "week", label: "Calendar week" },
            { value: "month", label: "Calendar month" },
          ],
        },
      ]}
      onClear={() => {
        setQ("");
        setStatus("");
        setSort("newest");
        setPeriod("");
        setSelectedDay(today);
        setPage(1);
      }}
    >
      {period && (
        <div className="hf-filter-field">
          <label>
            Calendar date
            <input
              type="date"
              value={selectedDay}
              onChange={event => {
                setSelectedDay(event.target.value || today);
                setPage(1);
              }}
            />
          </label>
        </div>
      )}
    </FilterBar>
    <DataState source={source} />
    {source.data && period && <section className="crm-panel interviewer-agenda" aria-label="Interview calendar">
      <h2>Schedule from {start} to {end}</h2>
      {!source.data.items.length && <EmptyState title="No matching interviews in this period." compact />}
      {source.data.items.map(row => <article key={row.id} data-today={calendarDay(row.startsAt, user.timezone) === today}>
        <div><strong>{row.candidateName}</strong> · {row.jobTitle}<br />
          <time dateTime={row.startsAt}>{time(row.startsAt)}</time> · {row.status}
          {calendarDay(row.startsAt, user.timezone) === today && <StatusBadge value="Today" tone="blue" />}
        </div>
        <CandidateButton variant="secondary" onClick={() => choose(row.id)}>View details</CandidateButton>
      </article>)}
    </section>}
    {source.data && !period && <div className="crm-table-wrap"><table>
      <thead><tr><th>Candidate</th><th>Job</th><th>Start</th><th>End</th><th>Interviewer</th><th>Format</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>{source.data.items.map(row => <tr key={row.id}><td>{row.candidateName}</td><td>{row.jobTitle}</td>
        <td>{time(row.startsAt)}</td><td>{time(row.endsAt)}</td><td>{row.interviewerName}</td><td>{row.mode}</td>
        <td><InterviewStatus status={row.status} /></td>
        <td><CandidateButton variant="secondary" onClick={() => choose(row.id)}>View details</CandidateButton></td></tr>)}
        {!source.data.items.length && <tr><td colSpan={8}><EmptyState title="No matching interviews." compact /></td></tr>}
      </tbody>
    </table></div>}
    {total > 0 && (
      <Pagination
        page={page}
        totalPages={last}
        onPageChange={setPage}
        total={total}
        pageSize={6}
        pages={pages}
        numbered
        showSinglePage
        itemLabel="interviews"
        label="Interview pages"
      />
    )}
  </>;
}

export function MyInterviews() { return <InterviewerInterviews personal />; }
