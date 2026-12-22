import { FilterBar } from "../components/shared/FilterBar";
import { EmptyState } from "../components/shared/EmptyState";
import { StatusBadge } from "../components/shared/StatusBadge";
import { Pagination as SharedPagination } from "../components/shared/Pagination";
import { ErrorState } from "../components/shared/ErrorState";
import { LoadingState } from "../components/shared/LoadingState";
import { useEffect, useState } from "react";
import { ArrowLeft, BriefcaseBusiness, Copy, MapPin } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Feedback } from "../Auth";
import { formValues, useAction, useData } from "../hooks";
import { useAuth } from "../session";
import Button from "./CandidateButton";
import "./candidate.css";

const employmentTypes = ["Full-time", "Part-time", "Contract", "Internship"];
const careersPath = "/careers";

export function DataState({ source, loading = "Loading…" }) {
  if (source.loading && !source.data) return <LoadingState message={loading} compact />;
  if (source.error) return (
    <ErrorState
      title="Unable to load data"
      message={source.error.message}
      onRetry={source.reload}
      compact
    />
  );
  return null;
}

export function Pagination({ data, page, setPage, numbered = false }) {
  if (!data?.total || (!numbered && data.total <= data.pageSize)) return null;

  return (
    <SharedPagination
      page={page}
      totalPages={Math.ceil(data.total / data.pageSize)}
      onPageChange={setPage}
      numbered={numbered}
      showSinglePage={numbered}
      total={numbered ? data.total : undefined}
      pageSize={data.pageSize}
      label="Candidate record pages"
    />
  );
}

function applyLink(jobId, user) {
  return user?.role === "CANDIDATE" ? `/candidate/apply/${jobId}` : `/candidate/login?job=${jobId}`;
}

function JobTags({ job }) {
  return <div className="candidate-job-tags">
    {job.location && <span><MapPin size={15} />{job.location}</span>}
    {(job.employment || job.workMode) && <span><BriefcaseBusiness size={15} />{[job.employment, job.workMode].filter(Boolean).join(" · ")}</span>}
    {job.department && <span>{job.department}</span>}
    {(job.experienceMin != null || job.experienceMax != null) && <span>{[job.experienceMin, job.experienceMax].filter(value => value != null).join("–")} years</span>}
    {(job.salaryMin != null || job.salaryMax != null) && <span>Salary {[job.salaryMin, job.salaryMax].filter(value => value != null).join("–")}</span>}
  </div>;
}

function CompanyName({ job }) {
  return job.companyName && <p className="candidate-company">
    {job.companyLogo && <img src={job.companyLogo} alt="" loading="lazy" referrerPolicy="no-referrer"
      onError={event => { event.currentTarget.hidden = true; }} />}
    {job.companyName}
  </p>;
}

export function JobCards({ jobs, applied = [], empty = "There are no published jobs right now." }) {
  const { user } = useAuth();
  const savedJobs = useData(user?.role === "CANDIDATE" ? "/api/candidate/saved-jobs" : null);
  const save = useAction({ successDuration: 5000 });
  return jobs.length ? <div className="candidate-job-grid">
    {save.notice && <div className="candidate-job-feedback"><Feedback notice={save.notice} /></div>}
    <DataState source={savedJobs} />
    {jobs.map(job => <article key={job.id} className="crm-panel candidate-job-card">
      <h2><Link to={`/careers/jobs/${job.id}`}>{job.name}</Link></h2>
      <CompanyName job={job} />
      <JobTags job={job} />
      {job.description && <p className="candidate-job-excerpt">{job.description}</p>}
      <div className="crm-actions">
        <Link to={`/careers/jobs/${job.id}`}>View details</Link>
        {applied.includes(job.id) ? <StatusBadge value="Applied" tone="blue" /> : <Button to={applyLink(job.id, user)}>Apply now</Button>}
        {savedJobs.data && <Button variant="secondary" disabled={save.busy || savedJobs.loading}
          aria-pressed={savedJobs.data.includes(job.id)} onClick={() => {
            const saved = savedJobs.data.includes(job.id);
            save.run(async () => {
              await api("/api/candidate/saved-jobs/" + job.id, { method: saved ? "DELETE" : "PUT" });
              savedJobs.reload();
            }, saved ? "Job removed from saved jobs." : "Job saved.");
          }}>{savedJobs.data.includes(job.id) ? "Remove saved job" : "Save job"}</Button>}
      </div>
    </article>)}
  </div> : <div className="crm-panel"><EmptyState title={empty} /></div>;
}

export function JobsList() {
  const [filters, setFilters] = useState({ q: "", location: "", employment: "", experience: "" });
  const [debounced, setDebounced] = useState(filters);
  const [page, setPage] = useState(1);
  const { user } = useAuth();
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(filters), 250);
    return () => clearTimeout(timer);
  }, [filters]);
  const valid = filters.experience === "" || (+filters.experience >= 0 && +filters.experience <= 40);
  const values = Object.fromEntries(Object.entries(debounced).filter(([, value]) => value));
  const source = useData(valid && (values.experience == null || (+values.experience >= 0 && +values.experience <= 40))
    ? "/api/candidate/jobs?" + new URLSearchParams({ ...values, page, limit: 12 }) : null);
  const locations = useData("/api/candidate/jobs/locations?q=" + encodeURIComponent(debounced.location.trim()));
  const applied = useData(user?.role === "CANDIDATE" ? "/api/candidate/applications/applied-jobs" : null);
  function change(event) {
    const { name, value } = event.target;
    setFilters(previous => ({ ...previous, [name]: value }));
    setPage(1);
  }
  return <section aria-label="Published jobs">
    <form className="crm-panel" onSubmit={event => event.preventDefault()}>
      <FilterBar
        search={filters.q}
        searchLabel="Search jobs"
        searchPlaceholder="Job title, company or keyword"
        onSearchChange={value => {
          setFilters(previous => ({ ...previous, q: value }));
          setPage(1);
        }}
        filters={[
          {
            name: "employment",
            label: "Employment type",
            value: filters.employment,
            onChange: value => {
              setFilters(previous => ({ ...previous, employment: value }));
              setPage(1);
            },
            options: [
              { value: "", label: "Any type" },
              ...employmentTypes.map(value => ({
                value,
                label: value,
              })),
            ],
          },
        ]}
      >
        <div className="hf-filter-field">
          <label htmlFor="career-location">Location</label>
          <input
            id="career-location"
            name="location"
            list="candidate-job-locations"
            value={filters.location}
            onChange={change}
            placeholder="City or region"
            maxLength={200}
          />
          <datalist id="candidate-job-locations">
            {locations.data?.map(location => (
              <option value={location} key={location} />
            ))}
          </datalist>
        </div>

        <div className="hf-filter-field">
          <label htmlFor="career-experience">Years of experience</label>
          <input
            id="career-experience"
            name="experience"
            type="number"
            min="0"
            max="40"
            step="0.01"
            value={filters.experience}
            onChange={change}
            aria-invalid={!valid}
            aria-describedby={!valid ? "experience-filter-error" : undefined}
          />
          {!valid && (
            <small id="experience-filter-error">
              Enter 0 to 40 years.
            </small>
          )}
        </div>

        <div className="crm-actions">
          <Button type="button" variant="text" onClick={event => {
            setFilters({ q: "", location: "", employment: "", experience: "" });
            setPage(1);
            event.currentTarget.form.querySelector('input[type="search"]')?.focus();
          }}>
            Clear search and filters
          </Button>
        </div>
      </FilterBar>
    </form>
    <DataState source={source} loading="Loading published jobs…" /><DataState source={applied} />
    {source.data && (user?.role !== "CANDIDATE" || applied.data) && <>
      <JobCards jobs={source.data.items} applied={applied.data} empty="No jobs found." />
      <Pagination data={source.data} page={page} setPage={setPage} />
    </>}
  </section>;
}

function CareerFrame({ children }) {
  const { user, home } = useAuth();
  return <div className="crm career-view">
    <header className="career-header"><Link className="auth-brand" to={careersPath}><span className="crm-brand-mark">H</span> HireFlow Careers</Link>
      <Link to={user ? home : "/candidate/login"}>{user ? "My workspace" : "Candidate sign in"}</Link>
    </header>
    <main className="career-main">{children}</main>
  </div>;
}

export function PublicCareers() {
  return <CareerFrame><header className="career-hero"><h1>Find your next role</h1>
    <p>Browse open positions and manage your applications in HireFlow.</p>
  </header><JobsList /></CareerFrame>;
}

function JobDetails({ job, preview = false }) {
  const action = useAction({ successDuration: 6000 });
  const { user } = useAuth();
  const applied = useData(!preview && user?.role === "CANDIDATE" ? "/api/candidate/applications/applied-jobs" : null);
  const details = [["Job description", job.description], ["Qualifications", job.qualification], ["Required skills", job.skills]];
  const experience = [job.experienceMin == null ? null : `Minimum ${job.experienceMin} years`,
    job.experienceMax == null ? null : `Maximum ${job.experienceMax} years`].filter(Boolean).join(" · ");
  return <article className="crm-panel candidate-job-detail">
    <header className="crm-heading"><div><h1>{job.name}</h1><CompanyName job={job} /><JobTags job={job} /></div>
      {!preview && <div className="crm-actions">
        {applied.data?.includes(job.id) ? <StatusBadge value="Applied" tone="blue" />
          : (user?.role !== "CANDIDATE" || applied.data) && <Button to={applyLink(job.id, user)}>Apply now</Button>}
        <button className="crm-secondary" disabled={action.busy} onClick={() => action.run(() => navigator.clipboard.writeText(window.location.href), "Job link copied.")}><Copy size={16} /> Share job</button>
      </div>}
    </header>
    <Feedback notice={action.notice} />
    <DataState source={applied} />
    {details.map(([label, value]) => value && <section key={label}><h2>{label}</h2><p>{value}</p></section>)}
    {experience && <section><h2>Experience</h2><p>{experience}</p></section>}
    {job.deadline && <section><h2>Application deadline</h2><p><time dateTime={job.deadline}>{job.deadline}</time> (UTC)</p></section>}
  </article>;
}

export function PublicJobPage() {
  const { jobId } = useParams();
  const source = useData(`/api/candidate/jobs/${jobId}`);
  return <CareerFrame><Link className="candidate-back" to={careersPath}><ArrowLeft size={16} /> All jobs</Link>
    <DataState source={source} loading="Loading job…" />
    {source.data && <JobDetails job={source.data} />}
  </CareerFrame>;
}

export function JobPreview() {
  const { jobId } = useParams();
  const source = useData(`/api/ats/jobs/${jobId}/public-preview`);
  return <><Link className="candidate-back" to={`/ats/jobs?record=${jobId}`}><ArrowLeft size={16} /> Back to job</Link>
    <DataState source={source} loading="Loading public preview…" />
    {source.data && <JobDetails job={source.data} preview />}
  </>;
}

export function CandidateRegistration() {
  const [parameters] = useSearchParams();
  const job = parameters.get("job");
  const jobId = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(job ?? "") ? job : undefined;
  const [resend, setResend] = useState(false);
  const action = useAction({ successDuration: 6000 });
  return <div className="crm auth-screen"><main className="auth-card crm-panel">
    <Link className="auth-brand" to={careersPath}><span className="crm-brand-mark">H</span> HireFlow Careers</Link>
    <h1>{resend ? "Resend verification link" : "Create a candidate account"}</h1>
    <Feedback notice={action.notice} />
    <form className="auth-form" onSubmit={event => {
      event.preventDefault();
      const values = formValues(event.currentTarget);
      action.run(async () => {
        const path = resend ? "/api/candidate/register/resend" : "/api/candidate/register";
        const result = await api(path, { method: "POST", body: resend ? { email: values.email, jobId } : { ...values, jobId } });
        return result;
      }, "If eligible, your verification link was requested. Check your inbox.");
    }}>
      {!resend && <label>Full name<input name="name" maxLength={200} autoComplete="name" required /></label>}
      <label>Email<input name="email" type="email" maxLength={254} autoComplete="email" required /></label>
      <p>Your email is used to verify your account and share recruiting updates. The recruiting team can review the information you submit with an application.</p>
      <button disabled={action.busy}>{resend ? "Request verification link" : "Register"}</button>
    </form>
    <div className="auth-links"><Link to={`/candidate/login${jobId ? `?job=${jobId}` : ""}`}>Already registered? Sign in</Link>
      <button className="crm-text-button" onClick={() => { setResend(!resend); action.clear(); }}>{resend ? "Create an account" : "Resend link"}</button></div>
  </main></div>;
}
