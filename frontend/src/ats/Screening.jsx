import { FilterBar } from "../components/shared/FilterBar";
import { ErrorState } from "../components/shared/ErrorState";
import { EmptyState } from "../components/shared/EmptyState";
import { LoadingState } from "../components/shared/LoadingState";
import { StatusBadge } from "../components/shared/StatusBadge";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, apiUrl } from "../api";
import { Feedback } from "../Auth";
import Button from "../candidate/CandidateButton";
import { useAction, useData } from "../hooks";

const root = "/api/ats/screening";
const blankQuestion = () => ({ prompt: "", options: ["", ""], correct: 0 });

export function ScreeningPlan({ id }) {
  const source = useData(root + "/jobs/" + id);
  if (source.error) return <ErrorState title="Unable to load screening data" message={source.error.message} compact />;
  if (source.loading || source.data === undefined) return <LoadingState message="Loading exam plan…" compact />;
  return <PlanForm key={source.data?.version ?? "new"} path={root + "/jobs/" + id} plan={source.data} reload={source.reload} />;
}

function PlanForm({ path, plan, reload }) {
  const action = useAction();
  const bank = useData(plan?.published ? null : root + "/question-bank");
  const [bankChoice, setBankChoice] = useState("");
  const [criteria, setCriteria] = useState(plan?.criteria.join("\n") ?? "");
  const [minutes, setMinutes] = useState(plan?.minutes ?? 30);
  const [questions, setQuestions] = useState(plan?.questions ?? [blankQuestion()]);
  function change(index, values) {
    setQuestions(previous => previous.map((question, position) => position === index ? { ...question, ...values } : question));
  }
  return <section className="ats-screening">
    <h3>Screening criteria and job exam</h3>
    <Feedback notice={action.notice} />
    {plan?.published && <p>This exam has been issued and is fixed for this job.</p>}
    <form onSubmit={event => {
      event.preventDefault();
      action.run(async () => {
        await api(path, { method: "PUT", body: {
          minutes: Number(minutes), criteria: criteria.split("\n").map(item => item.trim()).filter(Boolean), questions,
        } });
        reload();
      }, "Job exam saved.");
    }}>
      <fieldset disabled={action.busy || plan?.published}>
        <label>Job-related criteria, one per line<textarea required value={criteria} onChange={event => setCriteria(event.target.value)} /></label>
        <label>Exam minutes<input type="number" min="1" max="120" required value={minutes} onChange={event => setMinutes(event.target.value)} /></label>
        {questions.map((question, index) => <fieldset key={index}>
          <legend>Question {index + 1}</legend>
          <label>Prompt<textarea aria-label="Question prompt" required maxLength={1500} value={question.prompt} onChange={event => change(index, { prompt: event.target.value })} /></label>
          {question.options.map((option, position) => <label className="ats-screening-option" key={position}>
            <input type="radio" aria-label={"Mark option " + (position + 1) + " as correct"} name={"correct-" + index}
              checked={question.correct === position} onChange={() => change(index, { correct: position })} />
            <input required maxLength={200} aria-label={"Option " + (position + 1)} value={option}
              onChange={event => change(index, { options: question.options.map((value, n) => n === position ? event.target.value : value) })} />
          </label>)}
          <div className="ats-screening-actions">
            <button type="button" className="crm-secondary" disabled={question.options.length >= 6}
              onClick={() => change(index, { options: [...question.options, ""] })}>Add option</button>
            <button type="button" className="crm-secondary" disabled={question.options.length <= 2}
              onClick={() => change(index, { options: question.options.slice(0, -1), correct: Math.min(question.correct, question.options.length - 2) })}>Remove last option</button>
            <button type="button" className="crm-secondary" disabled={questions.length <= 1}
              onClick={() => setQuestions(previous => previous.filter((_, position) => position !== index))}>Remove question</button>
          </div>
        </fieldset>)}
        {bank.data?.length > 0 && <div className="ats-screening-actions">
          <label>Reuse a question<select value={bankChoice} onChange={event => setBankChoice(event.target.value)}>
            <option value="">Choose from recent job exams</option>
            {bank.data.map((entry, jobIndex) => <optgroup key={jobIndex} label={entry.job}>
              {entry.questions.map((question, questionIndex) => <option key={questionIndex} value={jobIndex + "/" + questionIndex}>{question.prompt}</option>)}
            </optgroup>)}
          </select></label>
          <button type="button" className="crm-secondary" disabled={!bankChoice || questions.length >= 50}
            onClick={() => {
              const [jobIndex, questionIndex] = bankChoice.split("/");
              setQuestions(previous => [...previous, bank.data[jobIndex].questions[questionIndex]]);
              setBankChoice("");
            }}>Copy question</button>
        </div>}
        <div className="ats-screening-actions">
          <button type="button" className="crm-secondary" disabled={questions.length >= 50} onClick={() => setQuestions(previous => [...previous, blankQuestion()])}>Add question</button>
          <button className="crm-button">Save job exam</button>
        </div>
      </fieldset>
    </form>
  </section>;
}

export function ApplicationScreening({ id, hasResume, users, onStageChange }) {
  const path = root + "/applications/" + id;
  const source = useData(path);
  const action = useAction();
  const screening = source.data?.screening;
  const [evidence, setEvidence] = useState({});
  const [excluded, setExcluded] = useState({});
  const [openingResults, setOpeningResults] = useState(false);
  function write(endpoint, method, body, message) {
    action.run(async () => {
      await api(path + endpoint, { method, body });
      source.reload();
      if (endpoint === "/send") onStageChange();
    }, message);
  }
  if (source.error) return <ErrorState title="Unable to load screening data" message={source.error.message} compact />;
  if (!source.data) return null;
  const matchingEvidence = Object.fromEntries(Object.entries({
    ...Object.fromEntries((screening?.matches ?? []).flatMap((item, index) => item.evidence ? [[index, item.evidence]] : [])),
    ...evidence,
  }).filter(([, value]) => value.trim()));
  const excludedMatches = (screening?.matches ?? []).flatMap((item, index) => (excluded[index] ?? item.excluded) ? [index] : []);
  const unsavedReview = (screening?.matches ?? []).some((item, index) =>
    (item.evidence ?? "") !== (evidence[index] ?? item.evidence ?? "").trim() ||
    Boolean(item.excluded) !== Boolean(excluded[index] ?? item.excluded));
  return <section className="ats-screening">
    <h3>Application screening</h3>
    <Feedback notice={action.notice} />
    {!source.data.plan && <p>Prepare a screening plan on the job first.</p>}
    {source.data.plan && !hasResume && <p>A submitted resume is required for matching.</p>}
    {source.data.plan && hasResume && !screening?.invitedUntil && <div className="ats-screening-actions">
      <button className="crm-secondary" disabled={action.busy} onClick={() => {
        setEvidence({}); setExcluded({}); write("/review", "PUT", {}, "Matching complete.");
      }}>Match resume</button>
    </div>}
    {screening && !source.data.currentReview && <p>Job criteria changed. Match the resume again before HR review.</p>}
    {screening && source.data.currentReview && <>
      <p><strong>{screening.score}%</strong> · {screening.eligible ? "Eligible" : "Below 75% eligibility threshold"}</p>
      {!screening.textAvailable && <p>Resume text was unavailable. Review the submitted document and enter supporting evidence by criterion.</p>}
      <ul>{screening.matches.map((match, index) => <li key={match.criterion}>
        <strong>{match.criterion}</strong> · {match.basis}
        {!screening.invitedUntil && <label className="ats-screening-option"><input type="checkbox"
          checked={Boolean(excluded[index] ?? match.excluded)}
          onChange={event => setExcluded(previous => ({ ...previous, [index]: event.target.checked }))} /> Exclude this match</label>}
        {screening.invitedUntil ? match.evidence && <p>{match.evidence}</p> :
          <label>Supporting resume evidence<input maxLength={1500} value={evidence[index] ?? match.evidence ?? ""}
            onChange={event => setEvidence(previous => ({
              ...Object.fromEntries(screening.matches.flatMap((item, n) => item.evidence ? [[n, item.evidence]] : [])),
              ...previous, [index]: event.target.value,
            }))} /></label>}
      </li>)}</ul>
      {!screening.invitedUntil && <div className="ats-screening-actions">
        <button className="crm-secondary" disabled={action.busy} onClick={() => write("/review", "PUT", {
          evidence: matchingEvidence, exclude: excludedMatches, approve: true,
        }, "HR review saved.")}>Save HR review</button>
        <button className="crm-button" disabled={action.busy || !screening.eligible || !screening.reviewedBy || unsavedReview || !source.data.currentReview}
          onClick={() => write("/send", "POST", undefined, "Test invitation queued.")}>Send Test</button>
      </div>}
      {screening.invitedUntil && <>
        <p>Test invitation queued. The link requires candidate sign-in.</p>
        {!openingResults && <button className="crm-secondary" onClick={() => setOpeningResults(true)}>Open exam results</button>}
        {openingResults && <ExamResults path={path} id={id} users={users} interviewer={source.data.interviewerId} reload={source.reload} onStageChange={onStageChange} />}
      </>}
    </>}
  </section>;
}

function ExamResults({ path, id, users, interviewer, reload, onStageChange }) {
  const source = useData(path + "/results");
  const action = useAction();
  const result = source.data;
  if (source.error) return <ErrorState title="Unable to load exam results" message={source.error.message} onRetry={source.reload} retryLabel="Refresh results" compact />;
  if (!result) return <LoadingState message="Loading exam results…" compact />;
  return <div>
    <h4>Exam result</h4>
    <p>{result.correct} of {result.total} correct</p>
    <ol>{result.questions.map((question, index) => <li key={index}>
      <strong>{question.prompt}</strong>
      <div>Candidate answer · {question.options[result.answers[index]] ?? "Unanswered"}</div>
      <div>Correct answer · {question.options[question.correct]}</div>
    </li>)}</ol>
    {!result.recordingDownloadReady && <>
      <p>Download becomes available two minutes after submission, once recording uploads have closed.</p>
      <button className="crm-secondary" onClick={source.reload}>Refresh recording status</button>
    </>}
    {["screen", "webcam"].map(kind => <div key={kind}>
      <h4>{kind === "screen" ? "Screen recordings" : "Webcam recordings"}</h4>
      {!result.recordings[kind]?.length && <p>No recording available.</p>}
      {result.recordings[kind]?.map(session => {
        const key = kind + "/" + session;
        const recordingPath = path + "/recordings/" + key;
        return <div key={key}>
          <video className="ats-screening-video" controls preload="none"
            aria-label={kind + " exam recording"} src={apiUrl(recordingPath)} />
          {result.recordingDownloadReady && <div className="ats-screening-actions">
            <a href={apiUrl(recordingPath + "?download=true")}>Download {kind} recording</a>
            {result.canConfirmRecordingDownload &&
              <button className="crm-secondary" disabled={action.busy} onClick={() => {
                if (!window.confirm("Have you saved and opened the downloaded recording? Confirming permanently deletes the server copy.")) return;
                action.run(async () => {
                  await api(recordingPath + "/confirm-download", { method: "POST" });
                  source.reload();
                }, "Download confirmed. Server copy deleted.");
              }}>Confirm {kind} download and delete server copy</button>}
          </div>}
        </div>;
      })}
      {result.deletedRecordings?.filter(item => item.kind === kind).map(item =>
        <p key={item.session}>Server copy deleted after HR confirmed download on {new Date(item.deletedAt).toLocaleString()}.</p>)}
    </div>)}
    <h4>Browser activity</h4>
    {result.activity.length ? <ul>{result.activity.map((item, index) => <li key={index}>
      {new Date(item.time).toLocaleString()} · {item.event}
    </li>)}</ul> : <p>No browser activity flags were recorded.</p>}
    <Feedback notice={action.notice} />
    <form key={result.review?.reviewedAt} onSubmit={event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      action.run(async () => {
        await api(path + "/results", { method: "PUT", body: { advance: form.get("decision") === "advance", notes: form.get("notes") } });
        source.reload();
        reload();
        onStageChange();
      }, "Exam review saved.");
    }}>
      <label>HR decision<select required name="decision" defaultValue={result.review ? (result.review.advance ? "advance" : "decline") : ""}>
        <option value="" disabled>Select a decision</option><option value="advance">Advance to interview</option><option value="decline">Do not advance</option>
      </select></label>
      <label>Review notes<textarea name="notes" required maxLength={1500} defaultValue={result.review?.notes ?? ""} /></label>
      <button className="crm-secondary" disabled={action.busy}>Save exam review</button>
    </form>
    {result.review?.advance && <form key={interviewer ?? "unassigned"} onSubmit={event => {
      event.preventDefault();
      const interviewerId = new FormData(event.currentTarget).get("interviewer");
      action.run(async () => {
        await api(path + "/interviewer", { method: "PUT", body: { interviewerId } });
        reload();
      }, "Interviewer assigned.");
    }}>
      <label>Interviewer<select name="interviewer" aria-label="Assigned interviewer" required defaultValue={interviewer ?? ""}>
        <option value="" disabled>Choose an interviewer</option>
        {users.filter(user => ["HIRING_MANAGER", "INTERVIEWER"].includes(user.role)).map(user => <option value={user.id} key={user.id}>{user.name}</option>)}
      </select></label>
      <div className="ats-screening-actions">
        <button className="crm-button" disabled={action.busy}>Assign interviewer</button>
        {interviewer && <Link to={"/ats/interviews?application=" + id + "&interviewer=" + interviewer}>Open interview scheduling</Link>}
      </div>
    </form>}
  </div>;
}

function AssignedResumePreview({ url, name }) {
  const [preview, setPreview] = useState({ loading: true });
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const response = await fetch(url + "?inline=true", { credentials: "include", signal: controller.signal });
      if (!response.ok || response.headers.get("content-type")?.split(";")[0] !== "application/pdf") {
        throw new Error("This PDF could not be opened. Try downloading the submitted résumé.");
      }
      const file = await response.blob();
      if (await file.slice(0, 5).text() !== "%PDF-") throw new Error("The submitted file could not be read as a PDF.");
      if (controller.signal.aborted) return;
      setPreview({ url: URL.createObjectURL(file) });
    }
    load().catch(error => { if (!controller.signal.aborted) setPreview({ error: error.message }); });
    return () => controller.abort();
  }, [url]);
  useEffect(() => () => { if (preview.url) URL.revokeObjectURL(preview.url); }, [preview.url]);
  if (preview.loading) return <LoadingState message="Loading résumé preview…" compact />;
  if (preview.error) return <ErrorState title="Unable to load resume preview" message={preview.error} compact />;
  return <iframe className="interviewer-resume-preview" src={preview.url} title={name + " PDF preview"} referrerPolicy="no-referrer" />;
}

export function InterviewAssignments() {
  const source = useData(root + "/assignments");
  const [candidate, setCandidate] = useState("");
  const [job, setJob] = useState("");
  const [status, setStatus] = useState("");
  const [interviewStatus, setInterviewStatus] = useState("");
  const [previewId, setPreviewId] = useState(null);
  const rows = source.data?.filter(row => row.candidate.toLowerCase().includes(candidate.trim().toLowerCase())
    && row.job.toLowerCase().includes(job.trim().toLowerCase()) && (!status || row.applicationStatus === status)
    && (!interviewStatus || (row.interviewStatus ?? "Not scheduled") === interviewStatus));
  return <>
    <header className="crm-heading"><h1>Interview assignments</h1></header>
    <FilterBar
      search={candidate}
      searchLabel="Search candidate"
      searchPlaceholder="Candidate name"
      searchMaxLength={null}
      onSearchChange={setCandidate}
      filters={[
        {
          name: "application-status",
          label: "Application status",
          value: status,
          onChange: setStatus,
          options: [
            { value: "", label: "All application statuses" },
            ...[...new Set(source.data?.map(row => row.applicationStatus))].map(value => ({
              value,
              label: value,
            })),
          ],
        },
        {
          name: "interview-status",
          label: "Assignment interview status",
          value: interviewStatus,
          onChange: setInterviewStatus,
          options: [
            { value: "", label: "All interview statuses" },
            ...[...new Set(source.data?.map(row => row.interviewStatus ?? "Not scheduled"))].map(value => ({
              value,
              label: value,
            })),
          ],
        },
      ]}
      onClear={() => {
        setCandidate("");
        setJob("");
        setStatus("");
        setInterviewStatus("");
      }}
    >
      <div className="hf-filter-field">
        <label htmlFor="screening-job-search">Search job role</label>
        <input
          id="screening-job-search"
          type="search"
          placeholder="Job role"
          value={job}
          onChange={event => setJob(event.target.value)}
        />
      </div>
    </FilterBar>
    {source.loading && <LoadingState message="Loading assignments…" compact />}
    {source.error && <ErrorState title="Unable to load screening data" message={source.error.message} compact />}
    {rows?.length === 0 && <EmptyState title="No matching assignments." compact />}
    <div className="candidate-stack">{rows?.map(row => {
      const resume = apiUrl(root + "/assignments/" + row.applicationId + "/resume");
      return <article className="crm-panel" key={row.applicationId}>
        <div className="crm-panel-head"><div><h2>{row.candidate}</h2><p>{row.job}</p></div>
          <StatusBadge value={row.applicationStatus} tone="blue" /></div>
        <p>Assignment reference <code>{row.applicationId}</code></p>
        {row.assignedAt && <p>Assigned {new Date(row.assignedAt).toLocaleDateString()}</p>}
        <p>Resume match <strong>{row.screeningScore}%</strong> · Exam completed · <strong>{row.correct} of {row.total} correct</strong></p>
        {row.resume && <p>{row.resume.fileName} · {Math.ceil(row.resume.size / 1024)} KB</p>}
        <div className="crm-actions">
          {row.hasResume && <Button variant="secondary" href={resume}>Download submitted resume</Button>}
          {row.resume?.mimeType === "application/pdf" && <Button variant="secondary" aria-expanded={previewId === row.applicationId}
            onClick={() => setPreviewId(value => value === row.applicationId ? null : row.applicationId)}>
            {previewId === row.applicationId ? "Close PDF preview" : "Preview PDF"}
          </Button>}
          {row.interviewId && <Button variant="secondary" to={"/ats/interviews?record=" + row.interviewId}>View interview</Button>}
        </div>
        {previewId === row.applicationId && row.resume?.mimeType === "application/pdf" &&
          <AssignedResumePreview url={resume} name={row.resume.fileName} />}
        <details><summary>View assignment details</summary><p className="ats-record-copy">{row.description}</p></details>
        {row.exam && <details><summary>View exam results</summary><ol>
          {row.exam.questions.map((question, index) => <li key={index}>
            <strong>{question.prompt}</strong>
            <p>Candidate answer: {question.options[row.exam.answers[index]] ?? "Unanswered"}</p>
            <p>Correct answer: {question.options[question.correct]}</p>
          </li>)}
        </ol></details>}
      </article>;
    })}</div>
  </>;
}
