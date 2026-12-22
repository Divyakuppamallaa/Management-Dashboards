import { FilterBar } from "../components/shared/FilterBar";
import { EmptyState } from "../components/shared/EmptyState";
import { StatusBadge } from "../components/shared/StatusBadge";
import Exam from "./Exam";
import ApplicationNextAction from "./ApplicationNextAction";
import PasswordSettings from "../PasswordSettings";
import Button from "./CandidateButton";
import { createContext, useContext, useEffect, useState } from "react";
import { Award, Bell, BriefcaseBusiness, CalendarDays, ClipboardList, FileText, LayoutDashboard, Settings2, UserRound } from "lucide-react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, apiUrl } from "../api";
import { Feedback } from "../Auth";
import { formValues, useAction, useData } from "../hooks";
import { useAuth } from "../session";
import WorkspaceShell from "../WorkspaceShell";
import { DataState, JobCards, JobsList, Pagination } from "./Careers";
import ResumeExtraction from "./ResumeExtraction";

const prefix = "/api/candidate";
const NoticesContext = createContext(null);
const PreferencesContext = createContext(null);
const profileFields = [
  ["name", "Full name"], ["phone", "Mobile number", "tel"], ["location", "Current location"],
  ["qualification", "Qualification"], ["institution", "University or institution"], ["graduationYear", "Graduation year", "number"],
  ["experience", "Years of experience", "number"], ["employmentStatus", "Employment status"],
  ["profileUrl", "LinkedIn or professional profile", "url"], ["portfolioUrl", "Portfolio URL", "url"],
  ["skills", "Skills", "textarea"], ["summary", "Professional summary", "textarea"],
  ["educationDetails", "Additional education details", "textarea"], ["workExperience", "Work experience", "textarea"],
  ["availability", "Availability"],
];

function Heading({ title, children, action }) {
  return <header className="crm-heading"><div><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</header>;
}

function useLocalDate() {
  const { user } = useAuth();
  const settings = useContext(PreferencesContext)?.data?.preferences;
  const format = new Intl.DateTimeFormat(settings?.language === "en" ? "en" : undefined, {
    dateStyle: settings?.dateStyle || "medium", timeStyle: "short", timeZone: user.timezone,
    hour12: settings?.timeFormat === "12h" ? true : settings?.timeFormat === "24h" ? false : undefined,
  });
  return value => format.format(new Date(value));
}

function ApplicationList({ items, empty }) {
  const date = useLocalDate();
  const copy = useAction({ successDuration: 3500 });
  if (!items.length) return <div><EmptyState title={empty || "You have not applied to any jobs yet."} compact /><div className="crm-actions"><Link to="/candidate/browse">Browse jobs</Link></div></div>;
  return <><Feedback notice={copy.notice} /><div className="crm-table-wrap"><table>
    <thead><tr><th>Job</th><th>Application ID</th><th>Applied</th><th>Status</th><th>Updated</th><th>Actions</th></tr></thead>
    <tbody>{items.map(item => <tr key={item.id}>
      <td>{item.jobTitle}</td><td><code title={item.id}>{item.id.slice(0, 8)}…</code> <Button type="button" variant="text" disabled={copy.busy} aria-label={"Copy application ID for " + item.jobTitle} onClick={() => copy.run(() => navigator.clipboard.writeText(item.id), "Application ID copied.")}>Copy</Button></td>
      <td>{date(item.createdAt)}</td><td><StatusBadge value={item.stage} tone="blue" /></td><td>{date(item.updatedAt)}</td><td><Button variant="secondary" to={"/candidate/applications/" + item.id}>View details</Button></td>
    </tr>)}</tbody>
  </table></div></>;
}

function Dashboard() {
  const source = useData(`${prefix}/dashboard`);
  const stats = source.data;
  return <>
    <Heading title="Dashboard" action={<Button to="/candidate/browse">Browse jobs</Button>}>
      Track your applications and next steps.
    </Heading><DataState source={source} />
    {stats && <>
      <div className="crm-metrics">
        {[["Applications", stats.applications, ClipboardList], ["Under review", stats.underReview, FileText], ["Upcoming interviews", stats.upcomingInterviews, CalendarDays],
          ["Offers", stats.offers, Award]].map(([label, value, Icon]) => <article key={label} className="crm-panel crm-metric candidate-metric"><span><Icon size={18} aria-hidden="true" /> {label}</span><strong>{value}</strong></article>)}
      </div>
      <div className="crm-grid">
        <section className="crm-panel"><div className="crm-panel-head"><h2>Profile completion</h2><Button variant="secondary" to="/candidate/profile">Edit profile</Button></div>
          <progress value={stats.profileCompletion} max={100} aria-label="Profile completion" /> <strong>{stats.profileCompletion}%</strong></section>
        <section className="crm-panel"><div className="crm-panel-head"><h2>Notifications</h2><Button variant="text" to="/candidate/notifications">View all</Button></div>
          {stats.notifications.items.length ? <ul className="candidate-list">{stats.notifications.items.slice(0, 3).map(item => <li key={item.id}><Link to={item.path}>{item.message}</Link></li>)}</ul>
            : <p>No unread notifications.</p>}</section>
      </div>
      <section className="crm-panel candidate-section"><div className="crm-panel-head"><h2>Recent applications</h2><Button variant="text" to="/candidate/applications">View all applications</Button>
        <Button variant="text" to="/candidate/interviews">View all interviews</Button></div>
        <ApplicationList items={stats.recent} /></section>
      <section className="candidate-section"><h2>Recently published jobs</h2><JobCards jobs={stats.jobs} applied={stats.appliedJobIds} /></section>
    </>}
  </>;
}

function Browse() {
  return <><Heading title="Browse jobs" /><JobsList /></>;
}

function ProfilePage() {
  const source = useData(`${prefix}/profile`);
  const action = useAction({ successDuration: 6000 });
  const { setUser } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const token = new URLSearchParams(location.hash.slice(1)).get("email-token");
  const profile = source.data;
  const [skills, setSkills] = useState(null);
  const [skill, setSkill] = useState("");
  const selectedSkills = skills ?? (profile?.skills || "").split(",").map(value => value.trim()).filter(Boolean);
  const required = ["name", "phone", "qualification", "graduationYear", "experience", "employmentStatus", "skills"];
  const complete = profile ? Math.round(100 * required.filter(field => profile[field] != null && profile[field] !== "").length / required.length) : 0;
  function addSkill() {
    const value = skill.trim();
    if (value && !value.includes(",") && !selectedSkills.some(item => item.toLowerCase() === value.toLowerCase())) {
      setSkills([...selectedSkills, value]);
      setSkill("");
    }
  }
  return <><Heading title="My Profile">Keep the details you share with recruiters up to date.</Heading>
    <Feedback notice={action.notice} /><DataState source={source} />
    {profile && <>
      <section className="crm-panel crm-editor"><h2>Profile completion</h2>
        <progress max="100" value={complete} aria-label="Profile completion" /> <strong>{complete}%</strong>
        <form className="crm-form" key={profile.email} onSubmit={event => {
          event.preventDefault();
          const body = { ...formValues(event.currentTarget), skills: selectedSkills.join(", ") };
          action.run(async () => {
            if (!selectedSkills.length) throw new Error("Add at least one skill.");
            const updated = await api(`${prefix}/profile/details`, { method: "PUT", body });
            setUser(user => ({ ...user, name: updated.name }));
            source.reload();
          }, "Profile saved.");
        }}>
          {[
            ["Personal information", ["name", "phone", "location"]],
            ["Education", ["qualification", "institution", "graduationYear", "educationDetails"]],
            ["Professional details", ["experience", "employmentStatus", "availability", "profileUrl", "portfolioUrl", "summary", "workExperience"]],
          ].map(([section, fields]) => <fieldset className="crm-wide candidate-profile-fields" key={section}>
            <legend>{section}</legend>
            {section === "Personal information" && <label>Verified email <span className="candidate-required" aria-hidden="true">*</span><input type="email" value={profile.email} readOnly /></label>}
            {profileFields.filter(([field]) => fields.includes(field)).map(([field, label, type]) =>
              <label key={field} className={type === "textarea" ? "crm-wide" : undefined}>{label}
                {required.includes(field) && <span className="candidate-required" aria-hidden="true"> *</span>}
                {field === "employmentStatus" ? <select name={field} required defaultValue={profile[field] ?? ""}>
                  <option value="">Select status</option>{["Employed", "Unemployed", "Student", "Self-employed", "Other"].map(status =>
                    <option key={status}>{status}</option>)}</select>
                  : field === "availability" ? <select name={field} defaultValue={profile[field] ?? ""}>
                      <option value="">Select availability</option>{["Available", "Notice period", "Not available"].map(value => <option key={value}>{value}</option>)}
                    </select>
                  : type === "textarea" ? <textarea name={field} rows="4" maxLength={20000} defaultValue={profile[field] ?? ""} />
                  : <input name={field} type={type || "text"} maxLength={field === "phone" ? 30 : field === "name" ? 200 : 300}
                    required={required.includes(field)} pattern={field === "phone" ? String.raw`[+\(\)0-9 .\-]{7,30}` : undefined}
                    min={field === "graduationYear" ? 1950 : field === "experience" ? 0 : undefined}
                    max={field === "graduationYear" ? 2100 : field === "experience" ? 40 : undefined}
                    step={field === "experience" ? "0.01" : undefined} defaultValue={profile[field] ?? ""} />}
              </label>)}
          </fieldset>)}
          <fieldset className="crm-wide candidate-skill-field"><legend>Skills <span className="candidate-required" aria-hidden="true">*</span></legend>
            <label>Add a skill<input list="candidate-skill-suggestions" value={skill} maxLength={100} onChange={event => setSkill(event.target.value)}
              onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); addSkill(); } }} /></label>
            <datalist id="candidate-skill-suggestions">{["Communication", "Project management", "Excel", "SQL", "JavaScript", "Python", "Customer service"].map(value => <option key={value} value={value} />)}</datalist>
            <Button variant="secondary" type="button" disabled={!skill.trim() || skill.includes(",") || selectedSkills.some(item => item.toLowerCase() === skill.trim().toLowerCase())} onClick={addSkill}>Add skill</Button>
            <div className="crm-actions">{selectedSkills.map((value, index) => <Button key={index} variant="text" type="button" aria-label={"Remove " + value}
              onClick={() => setSkills(selectedSkills.filter((_, item) => item !== index))}>{value} ×</Button>)}</div>
          </fieldset>
          <div className="crm-actions"><Button busy={action.busy}>Save profile</Button>
            <Button variant="text" to="/candidate/dashboard">Cancel</Button>
            <Button type="reset" variant="secondary" disabled={action.busy} onClick={() => { setSkills(null); setSkill(""); }}>Reset</Button></div>
        </form>
      </section>
      <section className="crm-panel crm-editor"><h2>Change verified email</h2>
        {token ? <div className="crm-actions candidate-section"><button disabled={action.busy} onClick={() => action.run(async () => {
          const updated = await api(`${prefix}/email/confirm`, { method: "POST", body: { token } });
          setUser(user => ({ ...user, email: updated.email }));
          source.reload();
          navigate("/candidate/profile", { replace: true });
        }, "Email verified and updated.")}>Verify new email</button><Link to="/candidate/profile" replace>Cancel</Link></div>
          : <form className="crm-form" onSubmit={event => {
            event.preventDefault();
            const body = formValues(event.currentTarget);
            action.run(() => api(`${prefix}/email`, { method: "POST", body }), "If available, a verification link was requested.");
          }}><label>New email<input name="email" type="email" required maxLength={254} /></label>
            <div className="crm-actions"><button disabled={action.busy}>Request verification link</button></div></form>}
      </section>
    </>}
  </>;
}

function ResumeControl({ source, allowDelete = false }) {
  const action = useAction({ successDuration: 6000 });
  const date = useLocalDate();
  const options = useData(prefix + "/resume/options");
  const [file, setFile] = useState(null);
  const [progress, setProgress] = useState(null);
  const resume = source.data;
  function upload(event) {
    event.preventDefault();
    action.run(async () => {
      if (!file || !/\.(pdf|docx)$/i.test(file.name)) throw new Error("Choose a PDF or DOCX file.");
      if (file.size > options.data.maxBytes) throw new Error("Resume exceeds the upload limit.");
      setProgress(0);
      try {
        await new Promise((resolve, reject) => {
          const request = new XMLHttpRequest();
          request.open("POST", apiUrl(prefix + "/resume?filename=" + encodeURIComponent(file.name)));
          request.withCredentials = true;
          request.setRequestHeader("Content-Type", file.type || "application/octet-stream");
          request.upload.onprogress = event => {
            if (event.lengthComputable) setProgress(Math.round(100 * event.loaded / event.total));
          };
          request.onload = () => {
            if (request.status >= 200 && request.status < 300) resolve();
            else {
              let message;
              try { message = JSON.parse(request.responseText).detail; } catch { /* Response may be HTML. */ }
              if (request.status === 401) window.dispatchEvent(new Event("hireflow-session-expired"));
              reject(new Error(typeof message === "string" ? message : "Resume upload failed."));
            }
          };
          request.onerror = () => reject(new Error("Network error while uploading the resume."));
          request.ontimeout = () => reject(new Error("Resume upload timed out."));
          request.timeout = 120000;
          request.send(file);
        });
        setFile(null);
        source.reload();
      } finally {
        setProgress(null);
      }
    }, "Resume uploaded.");
  }
  return <section className="crm-panel crm-editor">
    <h2>{resume ? "Current resume" : "Upload a resume"}</h2>
    <DataState source={source} loading="Loading resume…" /><DataState source={options} /><Feedback notice={action.notice} />
    {resume && <div className="candidate-resume">
      <strong><FileText size={17} aria-hidden="true" /> {resume.fileName}</strong>
      <small>{Math.ceil(resume.size / 1024)} KB · Uploaded {date(resume.uploadedAt)}</small>
      <div className="crm-actions">
        {resume.mimeType === "application/pdf" && <Button variant="secondary" href={apiUrl(prefix + "/resume/download?inline=true&resume_id=" + encodeURIComponent(resume.id))} target="_blank" rel="noreferrer">Preview PDF</Button>}
        <Button variant="secondary" href={apiUrl(prefix + "/resume/download?resume_id=" + encodeURIComponent(resume.id))}>Download</Button>
        {allowDelete && <Button variant="danger" disabled={action.busy} onClick={() => {
          if (window.confirm("Remove your current resume? Copies already submitted with applications will be kept.")) {
            action.run(async () => { await api(prefix + "/resume?resume_id=" + encodeURIComponent(resume.id), { method: "DELETE" }); source.reload(); }, "Resume removed.");
          }
        }}>Remove resume</Button>}
      </div>
    </div>}
    {resume && <ResumeExtraction key={resume.id} parsing={resume.parseResult} path={prefix + "/resume"} resumeId={resume.id} canEdit={allowDelete} reload={source.reload} />}
    <form className="crm-form" onSubmit={upload}>
      <label className="crm-wide candidate-dropzone"
        onDragOver={event => event.preventDefault()}
        onDrop={event => { event.preventDefault(); if (!action.busy) setFile(event.dataTransfer.files[0] || null); }}>
        Drop a resume here or choose a file
        <input key={file ? "selected" : "empty"} type="file" accept=".pdf,.docx" disabled={action.busy}
          onChange={event => setFile(event.target.files[0] || null)} />
        <small>PDF or DOCX{options.data && " · Maximum " + (Math.floor(options.data.maxBytes / 10485.76) / 100) + " MB"}</small>
        {file && <span>{file.name}</span>}
      </label>
      {progress != null && <div role="status"><progress max="100" value={progress} aria-label="Resume upload progress" /> {progress}%</div>}
      <div className="crm-actions"><Button busy={action.busy} disabled={!file || !options.data}>{resume ? "Replace resume" : "Upload resume"}</Button></div>
    </form>
  </section>;
}

function ResumePage() {
  const source = useData(`${prefix}/resume`);
  return <><Heading title="My Resume">Use your current resume for new applications.</Heading><ResumeControl source={source} allowDelete /></>;
}

function Apply() {
  const { jobId } = useParams();
  const job = useData(`${prefix}/jobs/${jobId}`);
  const profile = useData(`${prefix}/profile`);
  const resume = useData(`${prefix}/resume`);
  const applied = useData(prefix + "/applications/applied-jobs");
  const action = useAction({ successDuration: 6000 });
  const navigate = useNavigate();
  return <>
    <Heading title={job.data ? `Apply for ${job.data.name}` : "Apply for a job"} action={<Link to={"/careers/jobs/" + jobId}>View job</Link>} />
    <DataState source={job} /><DataState source={profile} /><DataState source={applied} /><Feedback notice={action.notice} />
    {applied.data?.includes(jobId) && <p className="crm-panel">You already applied to this job.</p>}
    {job.data && profile.data && applied.data && !applied.data.includes(jobId) && <>
      <section className="crm-panel crm-editor"><h2>Candidate details</h2>
        <p>{profile.data.name} · {profile.data.email}</p>
        {profile.data.phone && <p>{profile.data.phone}</p>}
        <Link to="/candidate/profile">Edit profile</Link>
      </section>
      <ResumeControl source={resume} />
      <form className="crm-form crm-panel" onSubmit={event => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        action.run(async () => {
          const application = await api(`${prefix}/applications`, { method: "POST", body: {
            jobId, resumeId: form.get("resumeId"), coverLetter: form.get("coverLetter").trim() || null, consent: form.has("consent"),
          } });
          navigate(`/candidate/applications/${application.id}`, { replace: true, state: { submitted: true } });
        });
      }}>
        <label>Resume<select name="resumeId" required key={resume.data?.id} defaultValue={resume.data?.id || ""}>
          <option value="">Choose a resume</option>{resume.data && <option value={resume.data.id}>{resume.data.fileName}</option>}</select></label>
        <label className="crm-wide">Cover letter (optional)<textarea name="coverLetter" maxLength={20000} rows="5" /></label>
        <label className="crm-wide ats-check"><input type="checkbox" name="consent" required /> Share this application and resume with the hiring team for this role.</label>
        <div className="crm-actions"><button disabled={action.busy || !resume.data || resume.loading}>Submit application</button>
          <Link to={`/careers/jobs/${jobId}`}>Cancel</Link></div>
      </form>
    </>}
  </>;
}

function Applications() {
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [stage, setStage] = useState("");
  const source = useData(prefix + "/applications?" + new URLSearchParams({ page, limit: 6, q: query, ...(stage && { stage }) }));
  return <><Heading title="My Applications" action={<button className="crm-secondary" onClick={source.reload}>Refresh</button>} />
    <div className="crm-panel">
      <FilterBar
        search={query}
        searchLabel="Search applications"
        searchPlaceholder="Search applications..."
        onSearchChange={value => {
          setQuery(value);
          setPage(1);
        }}
        filters={[
          {
            name: "status",
            label: "Status",
            value: stage,
            onChange: value => {
              setStage(value);
              setPage(1);
            },
            options: [
              { value: "", label: "All statuses" },
              ...[
                "Applied",
                "Screening",
                "Interview",
                "Offer",
                "Hired",
                "Rejected",
                "Withdrawn",
              ].map(value => ({
                value,
                label: value,
              })),
            ],
          },
        ]}
        onClear={() => {
          setQuery("");
          setStage("");
          setPage(1);
        }}
      />
    </div>
    <DataState source={source} />{source.data && <>
      <ApplicationList items={source.data.items} empty={query || stage ? "No applications match your filters." : undefined} />
      <Pagination data={source.data} page={page} setPage={setPage} numbered />
    </>}</>;
}

function InterviewList({ items, reload }) {
  const { user } = useAuth();
  const date = useLocalDate();
  const action = useAction({ successDuration: 6000 });
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: user.timezone, dateStyle: "short" });
  const groups = { Today: [], Upcoming: [], Completed: [], Cancelled: [], Past: [] };
  for (const item of items) {
    const key = ["Completed", "Cancelled"].includes(item.status) ? item.status
      : Date.parse(item.endsAt) <= now ? "Past" : day.format(new Date(item.startsAt)) === day.format(now) ? "Today" : "Upcoming";
    groups[key].push(item);
  }
  if (!items.length) return <EmptyState title="No interviews have been scheduled." compact />;
  return <div className="candidate-stack"><Feedback notice={action.notice} />{Object.entries(groups).filter(([, group]) => group.length).map(([label, group]) =>
    <section key={label}><h2>{label}</h2><div className="candidate-stack">{group.map(item => {
      const online = item.mode === "Video";
      const eligible = online && ["Today", "Upcoming"].includes(label) && ["Scheduled", "Rescheduled", "In Progress"].includes(item.status);
      const mayChange = item.allowCandidateChanges && Date.parse(item.startsAt) > now
        && ["Scheduled", "Rescheduled"].includes(item.status);
      let meeting;
      try {
        const url = new URL(item.location);
        if (eligible && ["https:", "http:"].includes(url.protocol) && !url.username && !url.password) meeting = url;
      } catch { /* The location can be plain text or empty. */ }
      const duration = Math.round((Date.parse(item.endsAt) - Date.parse(item.startsAt)) / 60000);
      const mode = meeting?.hostname.includes("teams.") ? "Microsoft Teams" : meeting?.hostname.includes("zoom.") ? "Zoom" : item.mode;
      return <article key={item.id} className="crm-panel">
        <div className="crm-panel-head"><div><h3>{item.jobTitle}</h3><p>{[item.interviewerName, mode, item.interviewType,
          duration > 0 && duration + " min"].filter(Boolean).join(" · ")}</p></div><StatusBadge value={item.status} tone="blue" /></div>
        <p className="candidate-interview-time">{date(item.startsAt)} – {date(item.endsAt)} ({user.timezone})</p>
        {(item.candidateInstructions || (!online && item.location)) && <details>
          <summary>View details</summary>
          {item.candidateInstructions && <p className="ats-record-copy">{item.candidateInstructions}</p>}
          {!online && item.location && <p>{item.location}</p>}
        </details>}
        <div className="crm-actions">{meeting && <Button href={meeting.href} target="_blank" rel="noreferrer">Join interview</Button>}
          {mayChange && !item.candidateRescheduleRequested && <Button variant="secondary" disabled={action.busy} onClick={() => {
            action.run(async () => { await api(prefix + "/interviews/" + item.id + "/request-reschedule", { method: "POST" }); reload(); },
              "Reschedule request sent.");
          }}>Request reschedule</Button>}
          {mayChange && <Button variant="danger" disabled={action.busy} onClick={() => {
            if (window.confirm("Cancel this interview? The hiring team will be notified.")) {
              action.run(async () => { await api(prefix + "/interviews/" + item.id + "/cancel", { method: "POST" }); reload(); },
                "Interview cancelled.");
            }
          }}>Cancel interview</Button>}
          <Button variant="secondary" to={"/candidate/applications/" + item.applicationId}>View application</Button></div>
        {mayChange && item.candidateRescheduleRequested && <p>Reschedule requested. Your current time remains scheduled until the hiring team changes it.</p>}
      </article>;
    })}</div></section>)}</div>;
}


function useApplicationInterviews(applicationId) {
  const [result, setResult] = useState(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();

    async function loadInterviews() {
      try {
        const items = [];
        let page = 1;

        while (!cancelled) {
          const data = await api(
            `${prefix}/interviews?application=${encodeURIComponent(applicationId)}&page=${page}`,
            { signal: controller.signal }
          );

          if (cancelled) return;

          if (!Array.isArray(data.items)) {
            throw new Error("Invalid interview response");
          }

          items.push(...data.items);

          const pageSize =
            data.pageSize ||
            data.limit ||
            data.items.length ||
            1;

          const totalPages =
            data.totalPages ??
            Math.ceil((data.total ?? items.length) / pageSize);

          if (page >= totalPages) break;

          if (!data.items.length) {
            throw new Error("Incomplete interview response");
          }

          page += 1;
        }

        if (!cancelled) {
          setResult({
            applicationId,
            revision,
            items,
            error: null
          });
        }
      } catch (error) {
        if (!cancelled && !controller.signal.aborted) {
          setResult({
            applicationId,
            revision,
            items: [],
            error
          });
        }
      }
    }

    loadInterviews();

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [applicationId, revision]);

  const current =
    result?.applicationId === applicationId &&
    result?.revision === revision;

  return {
    items: current ? result.items : [],
    loading: !current,
    error: current ? result.error : null,
    reload: () => setRevision(value => value + 1)
  };
}

function ApplicationDetail() {
  const { id } = useParams();
  const action = useAction({ successDuration: 6000 });
  const exam = useData(prefix + "/applications/" + id + "/exam");
  const noExamInvitation = exam.error?.status === 404;
  const [historyPage, setHistoryPage] = useState(1);
  const [interviewPage, setInterviewPage] = useState(1);
  const source = useData(`${prefix}/applications/${id}`);
  const history = useData(`${prefix}/applications/${id}/history?page=${historyPage}`);
  const interviews = useData(`${prefix}/interviews?application=${id}&page=${interviewPage}`);
  const nextActionInterviews = useApplicationInterviews(id);
  function reloadInterviews() {
    interviews.reload();
    nextActionInterviews.reload();
  }
  const date = useLocalDate();
  const location = useLocation();
  const navigate = useNavigate();
  const [submitted, setSubmitted] = useState(Boolean(location.state?.submitted));
  useEffect(() => {
    if (location.state?.submitted) navigate(location.pathname, { replace: true, state: null });
  }, [location.pathname, location.state, navigate]);
  useEffect(() => {
    if (!submitted) return undefined;
    const timeout = setTimeout(() => setSubmitted(false), 6000);
    return () => clearTimeout(timeout);
  }, [submitted]);
  const row = source.data;
  return <><Heading title={row?.jobTitle || "Application details"} action={<Button variant="secondary" to="/candidate/applications">All applications</Button>} />
    {submitted && <Feedback notice={{ text: "Application submitted." }} />}
    <Feedback notice={action.notice} />
    <DataState source={source} />
    {row && <>
      <section className="crm-panel crm-editor"><div className="crm-panel-head"><h2>Application</h2><StatusBadge value={row.stage} tone="blue" /></div>
        <p>Application ID {row.id}</p><p>Applied {date(row.createdAt)} · Updated {date(row.updatedAt)}</p>
        {row.consentAt && <p>You agreed to share this application and resume with the hiring team on {date(row.consentAt)}.</p>}
{row.resumeId && (
  <section
    className="candidate-application-links"
    aria-label="Application links"
  >
    <div className="candidate-application-link-row">
      <Button
        variant="secondary"
        href={apiUrl(prefix + "/applications/" + id + "/resume")}
      >
        Download submitted resume
      </Button>

      {row.resumeName && <small>{row.resumeName}</small>}
    </div>
  </section>
)}

        {row.coverLetter && <p className="ats-record-copy">{row.coverLetter}</p>}
        <div className="crm-actions">
          <Button variant="secondary" to={"/careers/jobs/" + row.jobId}>View job</Button>
          <Button variant="secondary" onClick={() => { source.reload(); history.reload(); reloadInterviews(); exam.reload(); }}>Refresh status</Button>
          {row.canWithdraw && <Button variant="danger" busy={action.busy} onClick={() => {
            if (window.confirm("Withdraw this application? Its history and submitted resume will be retained.")) {
              action.run(async () => {
                await api(prefix + "/applications/" + id + "/withdraw", { method: "POST" });
                source.reload();
                history.reload();
                reloadInterviews();
                exam.reload();
              }, "Application withdrawn.");
            }
          }}>Withdraw application</Button>}
        </div>
      </section>
      <ApplicationNextAction
  application={row}
  exam={noExamInvitation ? null : exam.data}
  interviews={nextActionInterviews.items}
  loading={
    source.loading ||
    exam.loading ||
    nextActionInterviews.loading
  }
  error={Boolean(
    source.error ||
    (exam.error && !noExamInvitation) ||
    nextActionInterviews.error
  )}
/>
      <section className="crm-panel crm-editor"><h2>Progress timeline</h2><DataState source={history} />
        {history.data && <><ol className="candidate-timeline">{history.data.items.map((entry, index) => <li key={`${entry.createdAt}-${index}`}>
          <strong>{entry.stage}</strong><time dateTime={entry.createdAt}>{date(entry.createdAt)}</time></li>)}</ol>
          <Pagination data={history.data} page={historyPage} setPage={setHistoryPage} /></>}</section>
      <h2 className="candidate-section">Interviews</h2><DataState source={interviews} />
      {interviews.data && <><InterviewList items={interviews.data.items} reload={reloadInterviews} />
        <Pagination data={interviews.data} page={interviewPage} setPage={setInterviewPage} /></>}
    </>}
  </>;
}

function Interviews() {
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number.parseInt(params.get("page"), 10) || 1);
  const application = params.get("application");
  const source = useData(prefix + "/interviews?" + new URLSearchParams({ page, ...(application && { application }) }));
  return <><Heading title="Interviews" action={<div className="crm-actions">
    {application && <Button variant="text" to="/candidate/interviews">All interviews</Button>}
    <Button variant="secondary" onClick={source.reload} disabled={source.loading}>Refresh</Button>
  </div>} />
    <DataState source={source} />{source.data && <><InterviewList items={source.data.items} reload={source.reload} />
      <Pagination data={source.data} page={page} setPage={value => {
        const next = new URLSearchParams(params);
        next.set("page", value);
        setParams(next);
      }} /></>}</>;
}

function Notifications() {
  const [page, setPage] = useState(1);
  const source = useData(`${prefix}/notifications?page=${page}`);
  const refreshBadge = useContext(NoticesContext);
  const date = useLocalDate();
  const action = useAction({ successDuration: 6000 });
  function mark(id) {
    action.run(async () => {
      await api(`${prefix}/notifications/${id ? `${id}/read` : "read-all"}`, { method: "POST" });
      source.reload();
      refreshBadge();
    }, id ? "Notification marked as read." : "Notifications marked as read.");
  }
  return <><Heading title="Notifications" action={<Button variant="secondary" busy={action.busy} disabled={!source.data?.unread} onClick={() => mark()}>Mark all as read</Button>} />
    <Feedback notice={action.notice} /><DataState source={source} />
    {source.data && <section className="crm-panel">
      {!source.data.items.length && <EmptyState title="No notifications yet." compact />}
      {source.data.items.map(item => <div className={"crm-list-row candidate-notice" + (item.read ? "" : " candidate-notice-unread")} key={item.id}>
        <div>{item.path.startsWith("/candidate/interviews") ? <CalendarDays size={16} aria-hidden="true" /> : <Bell size={16} aria-hidden="true" />}
          <p>{!item.read && <strong>Unread · </strong>}{item.message}</p><small>{date(item.createdAt)}</small></div>
        <div className="crm-actions">
          <Button variant={item.path.startsWith("/candidate/interviews") ? "primary" : "secondary"} to={item.path}>
            {item.path.startsWith("/candidate/interviews") ? "View interview" : item.path.startsWith("/candidate/applications") ? "View application" : "View details"}</Button>
          {!item.read && <Button variant="text" disabled={action.busy} onClick={() => mark(item.id)}>Mark as read</Button>}
        </div>
      </div>)}
      <Pagination data={{ ...source.data, pageSize: 25 }} page={page} setPage={setPage} />
    </section>}
  </>;
}

function AccountSettings() {
  const { logout } = useAuth();
  const action = useAction();
  const [closure, setClosure] = useState(null);
  return <section className="crm-panel candidate-section">
    <h2>Privacy and account management</h2>
    <Feedback notice={action.notice} />
    <p className="candidate-account-description">Download a JSON copy of your profile, preferences and recruitment records. Resume files are available from My Resume and My Applications.</p>
    <div className="crm-actions">
      <Button variant="secondary" href={apiUrl(prefix + "/account/export")}>Download my data</Button>
      <Button variant="danger" disabled={action.busy} onClick={() => setClosure("deactivate")}>Deactivate account</Button>
      <Button variant="danger" disabled={action.busy} onClick={() => setClosure("delete")}>Delete account</Button>
    </div>
    {closure && <form key={closure} className="crm-form candidate-section" onSubmit={event => {
      event.preventDefault();
      const password = new FormData(event.currentTarget).get("password");
      action.run(async () => {
        await api(prefix + "/account/close", { method: "POST", body: { action: closure, password } });
        await logout();
      });
    }}>
      <p className="crm-wide">{closure === "delete"
        ? "This closes your sign-in account and removes your saved jobs and portal preferences. Submitted applications, resumes and hiring records are retained."
        : "This signs you out and disables your account. Contact the hiring team to reactivate it."}</p>
      <label>Current password<input type="password" name="password" autoComplete="current-password" required maxLength={256} /></label>
      <div className="crm-actions crm-wide">
        <Button variant="danger" busy={action.busy}>{closure === "delete" ? "Confirm account deletion" : "Confirm deactivation"}</Button>
        <Button variant="secondary" type="button" disabled={action.busy} onClick={() => setClosure(null)}>Cancel</Button>
      </div>
    </form>}
  </section>;
}

function Settings() {
  const { user, setUser } = useAuth();
  const settings = useContext(PreferencesContext);
  const action = useAction({ successDuration: 6000 });
  const [zones] = useState(() => {
    const date = new Date();
    return [...new Set(["UTC", "Asia/Kolkata", ...(Intl.supportedValuesOf?.("timeZone") || [])])].map(zone => {
      const offset = new Intl.DateTimeFormat("en", { timeZone: zone, timeZoneName: "longOffset" }).formatToParts(date)
        .find(part => part.type === "timeZoneName")?.value.replace("GMT", "UTC");
      return [zone, offset];
    });
  });
  return <><Heading title="Settings" /><Feedback notice={action.notice} />
    <DataState source={settings} />
    {settings.data && <section className="crm-panel"><h2>Preferences</h2><form className="crm-form" onSubmit={event => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      action.run(async () => {
        const saved = await api(prefix + "/preferences", { method: "PUT", body: {
          timezone: values.get("timezone"), notify: values.has("notify"),
          preferences: { language: values.get("language"), dateStyle: values.get("dateStyle"), timeFormat: values.get("timeFormat"),
            applicationUpdates: values.has("applicationUpdates"), interviewUpdates: values.has("interviewUpdates"),
            inAppUpdates: values.has("inAppUpdates") },
        } });
        setUser(previous => ({ ...previous, timezone: saved.timezone, notify: saved.notify }));
        settings.reload();
      }, "Preferences saved.");
    }}><fieldset className="crm-wide candidate-profile-fields"><legend>Account preferences</legend>
        <label>Locale<select name="language" defaultValue={settings.data.preferences.language}>
          <option value="browser">Browser default</option><option value="en">English</option>
        </select></label>
        <label>Date format<select name="dateStyle" defaultValue={settings.data.preferences.dateStyle}>
          <option value="short">Short</option><option value="medium">Medium</option><option value="long">Long</option>
        </select></label>
        <label>Time format<select name="timeFormat" defaultValue={settings.data.preferences.timeFormat}>
          <option value="browser">Browser default</option><option value="12h">12-hour</option><option value="24h">24-hour</option>
        </select></label>
      </fieldset><fieldset className="crm-wide candidate-profile-fields"><legend>Time zone</legend>
        <label>Time zone<input name="timezone" list="candidate-timezones" defaultValue={user.timezone} placeholder="Asia/Kolkata" required maxLength={64} /></label>
        <datalist id="candidate-timezones">{zones.map(([zone, offset]) => <option key={zone} value={zone}>{offset}</option>)}</datalist>
      </fieldset>
      <fieldset className="crm-wide candidate-profile-fields"><legend>Notification preferences</legend>
        <label className="ats-check"><input name="notify" type="checkbox" defaultChecked={user.notify} /> Email updates</label>
        <label className="ats-check"><input name="inAppUpdates" type="checkbox" defaultChecked={settings.data.preferences.inAppUpdates} /> In-app updates</label>
        <label className="ats-check"><input name="applicationUpdates" type="checkbox" defaultChecked={settings.data.preferences.applicationUpdates} /> Application updates</label>
        <label className="ats-check"><input name="interviewUpdates" type="checkbox" defaultChecked={settings.data.preferences.interviewUpdates} /> Interview updates</label>
      </fieldset>
      <div className="crm-actions"><Button busy={action.busy}>Save preferences</Button><Button variant="secondary" type="reset" disabled={action.busy}>Reset</Button></div>
    </form></section>}
    <PasswordSettings allowLogoutAll cancelVariant="secondary" />
    <AccountSettings />
  </>;
}

const groups = [["Workspace", [
  ["dashboard", "Dashboard", Dashboard, LayoutDashboard], ["browse", "Browse Jobs", Browse, BriefcaseBusiness],
  ["applications", "My Applications", Applications, ClipboardList], ["interviews", "Interviews", Interviews, CalendarDays],
  ["profile", "My Profile", ProfilePage, UserRound], ["resume", "My Resume", ResumePage, FileText],
  ["notifications", "Notifications", Notifications, Bell], ["settings", "Settings", Settings, Settings2],
]]];
const extraRoutes = [["apply/:jobId", "Apply", Apply], ["applications/:id", "Application Details", ApplicationDetail], ["applications/:id/exam", "Job exam", Exam]];

export default function CandidateWorkspace() {
  const preferences = useData(prefix + "/preferences");
  const notices = useData(`${prefix}/notifications?unread=true`);
  const unread = notices.data?.unread ?? 0;
  return <NoticesContext.Provider value={notices.reload}>
    <PreferencesContext.Provider value={preferences}><WorkspaceShell kind="Candidate" groups={groups} extraRoutes={extraRoutes} headerAction={
      <Link className="crm-button crm-secondary candidate-bell" to="/candidate/notifications" aria-label={`Notifications (${unread} unread)`}>
        <Bell size={17} />{unread > 0 && <span>{unread}</span>}
      </Link>
    } /></PreferencesContext.Provider>
  </NoticesContext.Provider>;
}
