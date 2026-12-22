
import { FilterBar } from "../components/shared/FilterBar";
import { ErrorState } from "../components/shared/ErrorState";
import { LoadingState } from "../components/shared/LoadingState";
import { Pagination } from "../components/shared/Pagination";
import { EmptyState } from "../components/shared/EmptyState";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Plus } from "lucide-react";
import { api, apiUrl } from "../api";
import { Feedback } from "../Auth";
import { admins, atsWriters, useAuth } from "../session";
import { formValues, useAction, useData } from "../hooks";
import { ApplicationScreening, ScreeningPlan } from "./Screening";
import { Status } from "../crm/ui";
import { formatAtsDate } from "./hrState";
import {
  applications,
  candidates,
  interviews,
  jobs,
  referrals,
  stages,
} from "./recordsConfig";
import JobWorkspace from "./JobWorkspace";
import RecruiterQueueSections from "./RecruiterQueueSections";
import { SubmittedEvaluation } from "./InterviewerInterviews";
import CandidateDetails from "./CandidateDetails";
import ResumeExtraction from "../candidate/ResumeExtraction";

function localInput(value) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(
    date.getTime() - date.getTimezoneOffset() * 60000
  ).toISOString().slice(0, 16);
}

function Lookup({ field, value, editing }) {
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState(value || "");

  const results = useData(
    `${field.lookup}?q=${encodeURIComponent(search)}&limit=30`
  );

  const chosen = useData(
    selected
      ? `${field.lookup.replace(/\/$/, "")}/${selected}`
      : null
  );

  const matches = results.data?.items ?? [];

  const options =
    chosen.data && !matches.some(row => row.id === selected)
      ? [chosen.data, ...matches]
      : matches;

  return (
    <div className="ats-lookup">
      <label>
        Find {field.label.toLowerCase()}
        <input
          type="search"
          value={search}
          onChange={event => setSearch(event.target.value)}
        />
      </label>

      <label>
        {field.label}
        <select
          name={field.name}
          required={field.required}
          value={selected}
          onChange={event => setSelected(event.target.value)}
          disabled={editing && field.locked}
        >
          <option value="">
            Choose {field.label.toLowerCase()}
          </option>

          {selected &&
            !options.some(row => row.id === selected) && (
              <option value={selected}>
                Current {field.label.toLowerCase()}
              </option>
            )}

          {options.map(row => (
            <option key={row.id} value={row.id}>
              {row.name}
            </option>
          ))}
        </select>
      </label>

      {results.error && (
        <ErrorState
          title="Unable to load search results"
          message={results.error.message}
          compact
        />
      )}
    </div>
  );
}

function Editor({
  resource,
  record,
  options,
  companies,
  action,
  cancel,
  save,
  role,
}) {
  const [initial] = useState(record);
  const edit = Boolean(record.id);

  const fields = (
    edit && resource.editFields
      ? resource.editFields
      : resource.fields
  ).filter(field => !field.adminOnly || admins.includes(role));

  return (
    <section className="crm-panel crm-editor">
      <h2>
        {edit ? "Edit" : "Add"} {resource.singular}
      </h2>

      <form
        className="crm-form"
        onSubmit={event => {
          event.preventDefault();

          const values = formValues(event.currentTarget);

          for (const field of fields) {
            if (field.type === "checkbox") {
              values[field.name] = values[field.name] === "on";
            }

            if (
              field.type === "datetime-local" &&
              values[field.name]
            ) {
              values[field.name] = new Date(
                values[field.name]
              ).toISOString();
            }

            if (
              field.options &&
              values[field.name] === null &&
              field.default
            ) {
              values[field.name] = field.default;
            }
          }

          save(values);
        }}
      >
        {fields.map(field => {
          const value =
            initial[field.name] ?? field.default ?? "";

          let items =
            field.source === "companies"
              ? companies
              : field.source === "users"
                ? (options.users ?? []).filter(
                    item =>
                      !field.roles ||
                      field.roles.includes(item.role)
                  )
                : field.source === "jobs"
                  ? options.jobs
                  : field.options?.map(item => ({
                      id: item,
                      name: item,
                    }));

          if (
            field.source === "users" &&
            value &&
            !items.some(item => item.id === value)
          ) {
            items = [
              {
                id: value,
                name: "Current assignment (unavailable)",
              },
              ...items,
            ];
          }

          if (field.lookup) {
            return (
              <Lookup
                key={field.name}
                field={field}
                value={value}
                editing={edit}
              />
            );
          }

          if (field.type === "checkbox") {
            return (
              <label key={field.name} className="ats-check">
                <input
                  name={field.name}
                  type="checkbox"
                  defaultChecked={Boolean(value)}
                />
                {field.label}
              </label>
            );
          }

          return (
            <label
              key={field.name}
              className={
                field.type === "textarea" ? "crm-wide" : ""
              }
            >
              {field.label}
              {field.required ? " *" : ""}

              {items ? (
                <select
                  name={field.name}
                  defaultValue={value}
                  required={field.required}
                  disabled={edit && field.locked}
                >
                  <option value="">
                    Choose {field.label.toLowerCase()}
                  </option>

                  {items.map(item => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              ) : field.type === "textarea" ? (
                <textarea
                  name={field.name}
                  defaultValue={value}
                  rows="4"
                  maxLength={20000}
                  required={field.required}
                />
              ) : (
                <input
                  name={field.name}
                  type={field.type || "text"}
                  defaultValue={
                    field.type === "datetime-local"
                      ? localInput(value)
                      : value
                  }
                  min={field.min}
                  max={field.max}
                  step={field.step}
                  maxLength={
                    field.type
                      ? undefined
                      : field.name === "name"
                        ? 200
                        : 300
                  }
                  required={field.required}
                  readOnly={
                    edit &&
                    (field.locked ||
                      (field.name === "email" && initial.userId))
                  }
                />
              )}
            </label>
          );
        })}

        {resource === interviews && (
          <p className="crm-wide ats-help">
            Enter times in your device’s time zone. The schedule
            displays dates in your HireFlow time zone.
          </p>
        )}

        <div className="crm-actions">
          <button disabled={action.busy}>
            Save {resource.singular}
          </button>

          <button
            type="button"
            className="crm-secondary"
            onClick={cancel}
          >
            Cancel
          </button>
        </div>
      </form>
    </section>
  );
}

function ApplicationHistory({ id, user }) {
  const history = useData(
    `/api/ats/applications/${id}/history`
  );

  if (history.loading) {
    return (
      <LoadingState
        message="Loading stage history…"
        compact
      />
    );
  }

  if (history.error) {
    return (
      <ErrorState
        title="Unable to load stage history"
        message={history.error.message}
        compact
      />
    );
  }

  return (
    <section className="ats-history">
      <h3>Stage history</h3>

      {history.data?.map((row, index) => (
        <div
          className="crm-list-row"
          key={`${row.createdAt}-${index}`}
        >
          <Status value={row.stage} />
          <span>{row.actor}</span>
          <time>{formatAtsDate(row.createdAt, user)}</time>
        </div>
      ))}
    </section>
  );
}

function CandidateDocuments({ candidateId, canEdit, user, onRefresh }) {
  const path =
    `/api/ats/candidates/${encodeURIComponent(candidateId)}/documents`;

  const documents = useData(path);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  async function upload(event) {
    event.preventDefault();

    if (!file || busy) return;

    const formElement = event.currentTarget;
    const form = new FormData();

    form.append("file", file);

    setBusy(true);
    setMessage(null);

    try {
      await api(path, {
        method: "POST",
        body: form,
      });

      formElement.reset();
      setFile(null);
      documents.reload();
      onRefresh();

      setMessage({
        text: "Document uploaded successfully.",
      });
    } catch (error) {
      setMessage({
        text: error.message,
        error: true,
      });
    } finally {
      setBusy(false);
    }
  }

  function fileSize(size) {
    return size < 1024 * 1024
      ? `${(size / 1024).toFixed(1)} KB`
      : `${(size / (1024 * 1024)).toFixed(2)} MB`;
  }

  return (
    <section className="ats-documents ats-history">
      <div className="crm-panel-head">
        <h3>Candidate documents</h3>
      </div>

      <p className="ats-help">
        Private staff uploads and resumes submitted with applications.
      </p>

      {canEdit && (
        <form className="crm-form" onSubmit={upload}>
          <label className="crm-wide">
            Upload resume or document

            <input
              type="file"
              accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              required
              onChange={event =>
                setFile(event.target.files?.[0] || null)
              }
            />
          </label>

          <p className="ats-help">
            PDF, DOC or DOCX. Maximum file size: 10 MB.
          </p>

          <div className="crm-actions">
            <button
              type="submit"
              disabled={!file || busy}
            >
              {busy ? "Uploading…" : "Upload document"}
            </button>
          </div>
        </form>
      )}

      {message && (
        <p role={message.error ? "alert" : "status"}>
          {message.text}
        </p>
      )}

      {documents.loading && (
        <LoadingState
          message="Loading documents…"
          compact
        />
      )}

      {documents.error && (
        <ErrorState
          title="Unable to load documents"
          message={documents.error.message}
          compact
        />
      )}

      {!documents.loading &&
        !documents.error &&
        (documents.data?.length ? (
          <div className="ats-document-list">
            {documents.data.map(doc => (
              <div className="ats-history" key={doc.id}><div className="crm-list-row">
                <div>
                  <strong>{doc.filename}</strong>

                  <p className="ats-help">
                    {fileSize(doc.fileSize)} ·{" "}
                    {formatAtsDate(doc.createdAt, user)} · {doc.origin === "portal" ? "Submitted resume" : "Staff document"}
                  </p>
                </div>

                <a
                  href={apiUrl(
                    `${path}/${encodeURIComponent(doc.id)}/download`
                  )}
                  className="crm-button"
                >
                  Download
                </a>
              </div><ResumeExtraction parsing={doc.parseResult} path={`${path}/${doc.id}`} canEdit={canEdit} reload={documents.reload} /></div>
            ))}
          </div>
        ) : (
          <p className="ats-help">
            No documents uploaded for this candidate yet.
          </p>
        ))}
    </section>
  );
}

export function RecordPage({ resource, board = false }) {
  const { user } = useAuth();
  const canEdit = atsWriters.includes(user.role);

  const [params, setParams] = useSearchParams();

  const id = params.get(
    resource === applications ? "application" : "record"
  );

  const [editing, setEditing] = useState(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState(
    () => resource === applications ? "" : params.get("status") || ""
  );
  const [sort, setSort] = useState("newest");
  const [page, setPage] = useState(1);
  const [job, setJob] = useState(
    params.get("job") || ""
  );
  const [source, setSource] = useState("");
  const [stage, setStage] = useState(() => resource === applications ? params.get("status") || "" : "");
  const [candidateFilters, setCandidateFilters] = useState({});

  function setCandidateFilter(key, value) {
    setCandidateFilters(previous => ({ ...previous, [key]: value }));
    setPage(1);
  }

  function selectCandidateJob(value) {
    setJob(value);
    setPage(1);
  }

  // Saved views state
  const [savedViews, setSavedViews] = useState(() => {
    try {
      return JSON.parse(
        localStorage.getItem("hireflow-ats-saved-views") || "[]"
      );
    } catch {
      return [];
    }
  });

  const [selectedSavedView, setSelectedSavedView] =
    useState("");

  const action = useAction({
    successDuration: resource === jobs ? 6000 : 0,
  });

  const options = useData("/api/ats/options");

  const companies = useData(
    resource === jobs ? "/api/crm/company-options" : null
  );

  const path = `/api/ats/${resource.path}`;

  const query = new URLSearchParams({
    q: search,
    sort,
    page: String(page),
  });

  const selectedStage = resource === applications ? stage : status;
  if (selectedStage) query.set("status", selectedStage);

  if ((resource === applications || resource === candidates) && job) {
    query.set("job_id", job);
  }

  if (resource === candidates) {
    for (const [key, value] of Object.entries(candidateFilters)) {
      if (value !== "" && value != null) query.set(key, String(value));
    }
  }

  if (resource === applications && source) {
    query.set("source", source);
  }

  const list = useData(
    `${path}${resource.collectionSlash ? "/" : ""}?${query}`
  );

  const detail = useData(id ? `${path}/${id}` : null);

  const reloadDetail = detail.reload;

  useEffect(() => {
    if (resource !== interviews || !id || editing) {
      return undefined;
    }

    window.addEventListener("focus", reloadDetail);

    return () =>
      window.removeEventListener("focus", reloadDetail);
  }, [resource, id, editing, reloadDetail]);

  // Save views to browser storage
  useEffect(() => {
    localStorage.setItem(
      "hireflow-ats-saved-views",
      JSON.stringify(savedViews)
    );
  }, [savedViews]);

  const records = list.data?.items ?? [];
  const current = detail.data;
  const tableColumns = resource === candidates && !job ? resource.columns.filter(([key]) => key !== "match") : resource.columns;

  const publicListing = useData(
    resource === jobs && current?.publishedAt
      ? `/api/candidate/jobs/${current.id}`
      : null
  );

  const last = Math.max(
    1,
    Math.ceil(
      (list.data?.total ?? 0) /
        (list.data?.pageSize ?? 25)
    )
  );

  // Save current filter combination
  function saveCurrentView() {
    const name = window.prompt(
      "Enter a name for this saved view:"
    );

    if (!name || !name.trim()) return;

    const newView = {
      id: String(Date.now()),
      name: name.trim(),
      filters: {
        search,
        status,
        job,
        source,
        stage,
        sort,
      },
    };

    setSavedViews(previous => [
      ...previous,
      newView,
    ]);

    setSelectedSavedView(newView.id);
  }

  // Apply a saved filter combination
  function applySavedView(viewId) {
    setSelectedSavedView(viewId);

    const view = savedViews.find(
      item => item.id === viewId
    );

    if (!view) return;

    setSearch(view.filters.search || "");
    setStatus("");
    setJob(view.filters.job || "");
    setSource(view.filters.source || "");
    setStage(view.filters.stage || view.filters.status || "");
    setSort(view.filters.sort || "newest");

    setPage(1);
  }

  // Delete selected saved view
  function deleteSavedView() {
    if (!selectedSavedView) return;

    setSavedViews(previous =>
      previous.filter(
        item => item.id !== selectedSavedView
      )
    );

    setSelectedSavedView("");
  }

  function refresh() {
    list.reload();
    detail.reload();

    if (resource === jobs) {
      options.reload();
      publicListing.reload();
    }
  }

  function select(record) {
    setEditing(null);

    setParams(previous => {
      const next = new URLSearchParams(previous);
      const key =
        resource === applications
          ? "application"
          : "record";

      if (record) {
        next.set(key, record.id);
      } else {
        next.delete(key);
      }

      return next;
    });

    window.scrollTo({ top: 0 });
  }

  async function save(values) {
    const edited = editing?.id;

    const changed = await action.run(
      async () => {
        const row = await api(
          edited
            ? `${path}/${edited}`
            : `${path}${resource.collectionSlash ? "/" : ""}`,
          {
            method: edited ? "PUT" : "POST",
            body: values,
          }
        );

        refresh();
        setEditing(null);
        select(row);
      },
      `${
        resource.singular[0].toUpperCase() +
        resource.singular.slice(1)
      } saved.`
    );

    if (changed && !edited) {
      setPage(1);
    }
  }

  function move(row, next) {
    return action.run(
      async () => {
        await api(`${path}/${row.id}/stage`, {
          method: "PUT",
          body: { stage: next },
        });

        refresh();
      },
      "Application stage saved."
    );
  }

  function remove(row) {
    if (!confirm(`Delete ${row.name}?`)) return;

    action.run(
      async () => {
        await api(`${path}/${row.id}`, {
          method: "DELETE",
        });

        select(null);
        refresh();

        if (records.length === 1 && page > 1) {
          setPage(page - 1);
        }
      },
      "Record deleted."
    );
  }

  function display(row, key) {
    if (resource === candidates) {
      if (key === "hasResume") return row.hasResume ? "On file" : "—";
      if (key === "potentialDuplicates") return row.potentialDuplicates ? `${row.potentialDuplicates} possible` : "—";
      if (key === "match") return row.match?.score == null ? "—" : `${row.match.score}%`;
      if (key === "experience") return row.experience == null ? "—" : `${row.experience} yrs`;
      if (key === "contact") return <>{row.email || "—"}{row.phone && <><br />{row.phone}</>}</>;
    }
    if (key === "source") {
      return row.source || "ATS";
    }

    if (key === "startsAt" || key === "endsAt") {
      return formatAtsDate(row[key], user);
    }

    if (key === "jobId") {
      return (
        options.data?.jobs.find(
          item => item.id === row[key]
        )?.name || "Job"
      );
    }

    if (key === "companyId") {
      return (
        companies.data?.find(
          item => item.id === row[key]
        )?.name || "Company"
      );
    }

    if (
      key === "interviewerId" ||
      key === "managerId" ||
      key === "recruiterId"
    ) {
      return (
        options.data?.users.find(
          item => item.id === row[key]
        )?.name ||
        (row[key] === user.id ? user.name : "—")
      );
    }

    return row[key] ?? "—";
  }

  function stageControl(row) {
    return (
      canEdit &&
      resource === applications &&
      row.stage !== "Withdrawn" && (
        <select
          aria-label={`Stage for ${row.name}`}
          value={row.stage}
          disabled={action.busy}
          onChange={event =>
            move(row, event.target.value)
          }
        >
          {stages
            .filter(value => value !== "Withdrawn")
            .map(value => (
              <option key={value}>{value}</option>
            ))}
        </select>
      )
    );
  }

  // Clear all filters
  function clearAllFilters() {
    setSearch("");
    setStatus("");
    setJob("");
    setSource("");
    setStage("");
    setCandidateFilters({});
    setSort("newest");
    setPage(1);
    setSelectedSavedView("");
  }

  // Active filters
  const activeFilters = [
    search && {
      label: `Search: ${search}`,
      clear: () => setSearch(""),
    },
    status && {
      label: `Status: ${status}`,
      clear: () => setStatus(""),
    },
    job && {
      label: `Job: ${job}`,
      clear: () => setJob(""),
    },
    source && {
      label: `Source: ${source}`,
      clear: () => setSource(""),
    },
    stage && {
      label: `Stage: ${stage}`,
      clear: () => setStage(""),
    },
  ].filter(Boolean);

  return (
    <>
      <header className="crm-heading">
        <div>
          <h1>
            {board
              ? "Recruitment Pipeline"
              : resource.title}
          </h1>

          <p>
            {board
              ? "Review applications and move them through hiring stages."
              : resource.description}
          </p>
        </div>

        {canEdit && (
          <button
            onClick={() => {
              action.clear();

              setEditing(
                resource === applications
                  ? { jobId: job }
                  : resource === interviews
                    ? {
                        applicationId:
                          params.get("application"),
                        interviewerId:
                          params.get("interviewer"),
                      }
                    : {}
              );

              window.scrollTo({ top: 0 });
            }}
          >
            <Plus size={16} />
            Add {resource.singular}
          </button>
        )}
      </header>

      <Feedback notice={action.notice} />

      {!board && resource === applications && canEdit && <RecruiterQueueSections type="applications" />}
      {resource === interviews && <RecruiterQueueSections type="interviews" />}

      {editing && (
        <Editor
          key={editing.id || "new"}
          resource={resource}
          action={action}
          save={save}
          record={editing}
          options={options.data || {}}
          companies={companies.data || []}
          role={user.role}
          cancel={() => setEditing(null)}
        />
      )}

      {id && !editing && (
        <section className="crm-panel crm-editor">
          {detail.loading && (
            <LoadingState
              message="Loading record…"
              compact
            />
          )}

          {detail.error && (
            <ErrorState
              title="Unable to load record details"
              message={detail.error.message}
              compact
            />
          )}

          {current && (
            <>
              <div className="crm-panel-head">
                <h2>{current.name}</h2>

                <button
                  className="crm-secondary"
                  onClick={() => select(null)}
                >
                  Close details
                </button>
              </div>

              <dl className="crm-details">
                {resource.columns
                  .filter(([key]) => key !== "name" && (resource !== candidates || !["hasResume", "potentialDuplicates", "match"].includes(key)))
                  .map(([key, label]) => (
                    <div key={key}>
                      <dt>{label}</dt>
                      <dd>{display(current, key)}</dd>
                    </div>
                  ))}
              </dl>

              {current.description && (
                <p className="ats-record-copy">
                  {current.description}
                </p>
              )}

              {current.notes && (
                <p className="ats-record-copy">
                  {current.notes}
                </p>
              )}

              {resource === candidates && (
                <><CandidateDetails key={`profile-${current.id}`} candidate={current} jobs={options.data?.jobs ?? []}
                    job={job} setJob={selectCandidateJob} user={user} />
                  <CandidateDocuments
                  key={`documents-${current.id}`}
                  candidateId={current.id}
                  canEdit={canEdit}
                  user={user}
                  onRefresh={list.reload}
                /></>
              )}

              {resource === applications &&
                current.coverLetter && (
                  <section className="ats-history">
                    <h3>Candidate cover letter</h3>
                    <p className="ats-record-copy">
                      {current.coverLetter}
                    </p>
                  </section>
                )}

              {resource === applications &&
                current.resumeId && (
                  <p>
                    <a
                      href={apiUrl(
                        `${path}/${current.id}/resume`
                      )}
                    >
                      Download submitted resume
                    </a>
                  </p>
                )}

              {resource === jobs && <JobWorkspace job={current} recruiter={current.recruiterId ? display(current, "recruiterId") : "Unassigned"} />}

              {canEdit && resource === jobs && (
                <ScreeningPlan
                  key={current.id}
                  id={current.id}
                />
              )}

              {canEdit &&
                resource === applications && (
                  <ApplicationScreening
                    key={current.id}
                    id={current.id}
                    hasResume={Boolean(current.resumeId)}
                    users={options.data?.users ?? []}
                    onStageChange={refresh}
                  />
                )}

              {current.location &&
                resource === interviews && (
                  <p className="ats-record-copy">
                    Location or link {current.location}
                  </p>
                )}

              {resource === interviews &&
                current.candidateInstructions && (
                  <p className="ats-record-copy">
                    Candidate instructions{" "}
                    {current.candidateInstructions}
                  </p>
                )}

              {resource === interviews &&
                current.candidateRescheduleRequested && (
                  <p role="status">
                    The candidate requested a new interview time.
                  </p>
                )}

              {current.profileUrl && (
                <a
                  href={current.profileUrl}
                  target="_blank"
                  rel="noreferrer"
                >
                  Open candidate profile
                </a>
              )}

              <div className="crm-actions">
                {canEdit && (
                  <button
                    className="crm-secondary"
                    onClick={() => setEditing(current)}
                  >
                    Edit {resource.singular}
                  </button>
                )}

                {stageControl(current)}

                {resource === jobs && (
                  <Link
                    className="crm-button"
                    to={`/ats/applications?job=${current.id}`}
                  >
                    View applications
                  </Link>
                )}

                {resource === jobs &&
                  current.requirementId &&
                  admins.includes(user.role) && (
                    <Link to={`/crm/jobs?job=${current.id}`}>
                      View CRM hiring progress
                    </Link>
                  )}

                {canEdit && (
                  <button
                    className="crm-danger"
                    disabled={action.busy}
                    onClick={() => remove(current)}
                  >
                    Delete {resource.singular}
                  </button>
                )}
              </div>

              {resource === jobs && (
                <section className="ats-history">
                  <h3>Public listing</h3>

                  <p>
                    {current.internalOnly
                      ? "Internal only"
                      : !current.publishedAt
                        ? "Unpublished"
                        : publicListing.loading
                          ? "Checking public visibility…"
                          : publicListing.data
                            ? "Published"
                            : "Unavailable to applicants"}
                  </p>

                  <div className="crm-actions candidate-section">
                    {canEdit && (
                      <button
                        disabled={
                          action.busy ||
                          (!current.publishedAt &&
                            (current.status !== "Active" ||
                              current.internalOnly))
                        }
                        onClick={() => {
                          const published =
                            !current.publishedAt;

                          action.run(async () => {
                            await api(
                              `${path}/${current.id}/publication`,
                              {
                                method: "PUT",
                                body: { published },
                              }
                            );

                            refresh();
                          },
                          published
                            ? "Job published."
                            : "Job unpublished.");
                        }}
                      >
                        {current.publishedAt
                          ? "Unpublish Job"
                          : "Publish Job"}
                      </button>
                    )}

                    <Link
                      to={`/ats/jobs/preview/${current.id}`}
                    >
                      Public preview
                    </Link>

                    {publicListing.data &&
                      !publicListing.error && (
                        <>
                          <Link
                            to={`/careers/jobs/${current.id}`}
                          >
                            Open public job
                          </Link>

                          <button
                            className="crm-secondary"
                            disabled={action.busy}
                            onClick={() =>
                              action.run(
                                () =>
                                  navigator.clipboard.writeText(
                                    new URL(
                                      `/careers/jobs/${current.id}`,
                                      window.location.origin
                                    ).href
                                  ),
                                "Job link copied."
                              )
                            }
                          >
                            Copy Job Link
                          </button>
                        </>
                      )}
                  </div>
                </section>
              )}

              {resource === applications && (
                <ApplicationHistory
                  key={`${current.id}-${current.updatedAt}`}
                  id={current.id}
                  user={user}
                />
              )}

              {resource === interviews &&
                current.submittedEvaluation && (
                  <SubmittedEvaluation
                    evaluation={current.submittedEvaluation}
                  />
                )}

              {resource === interviews &&
                current.status !== "Cancelled" &&
                (canEdit ||
                  current.interviewerId === user.id) && (
                  <form
                    className="crm-form ats-history"
                    key={JSON.stringify([
                      current.id,
                      current.feedback,
                    ])}
                    onSubmit={event => {
                      event.preventDefault();

                      const values = formValues(
                        event.currentTarget
                      );

                      action.run(async () => {
                        await api(
                          `${path}/${current.id}/feedback`,
                          {
                            method: "POST",
                            body: values,
                          }
                        );

                        select(null);
                        refresh();
                      }, "Interview feedback saved.");
                    }}
                  >
                    <label className="crm-wide">
                      Interview feedback

                      <textarea
                        name="feedback"
                        defaultValue={current.feedback || ""}
                        required
                        rows="3"
                        maxLength="20000"
                      />
                    </label>

                    <div className="crm-actions">
                      <button disabled={action.busy}>
                        Save feedback
                      </button>
                    </div>
                  </form>
                )}
            </>
          )}
        </section>
      )}

      {/* SAVED VIEWS */}
      {resource === applications && (
        <section className="crm-panel ats-saved-views">
          <div className="crm-panel-head">
            <h3>Saved Views</h3>
          </div>

          <div className="crm-actions">
            <select
              aria-label="Choose a saved view"
              value={selectedSavedView}
              onChange={event =>
                applySavedView(event.target.value)
              }
            >
              <option value="">
                Choose a saved view
              </option>

              {savedViews.map(view => (
                <option key={view.id} value={view.id}>
                  {view.name}
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={saveCurrentView}
            >
              Save current view
            </button>

            <button
              type="button"
              className="crm-secondary"
              disabled={!selectedSavedView}
              onClick={deleteSavedView}
            >
              Delete view
            </button>
          </div>
        </section>
      )}

      <FilterBar
        search={search}
        searchLabel={`Search ${resource.title.toLowerCase()}`}
        searchPlaceholder={`Search ${resource.title.toLowerCase()}...`}
        onSearchChange={value => {
          setSearch(value);
          setPage(1);
          setSelectedSavedView("");
        }}
        filters={[
          ...(resource !== applications && resource.statuses
            ? [
                {
                  name: "status",
                  label: "Filter by status",
                  value: status,
                  onChange: value => {
                    setStatus(value);
                    setPage(1);
                    setSelectedSavedView("");
                  },
                  options: [
                    {
                      value: "",
                      label: "All statuses",
                    },
                    ...resource.statuses.map(value => ({
                      value,
                      label: value,
                    })),
                  ],
                },
              ]
            : []),

          ...(resource === applications
            ? [
                {
                  name: "source",
                  label: "Filter by source",
                  value: source,
                  onChange: value => {
                    setSource(value);
                    setPage(1);
                    setSelectedSavedView("");
                  },
                  options: [
                    {
                      value: "",
                      label: "All sources",
                    },
                    ...[
                      ...new Set(
                        ["ATS", "Candidate Portal", "Referral", source, ...records.map(item => item.source)]
                          .filter(Boolean)
                      ),
                    ]
                      .sort()
                      .map(value => ({
                        value,
                        label: value,
                      })),
                  ],
                },
                {
                  name: "stage",
                  label: "Filter by application stage",
                  value: stage,
                  onChange: value => {
                    setStage(value);
                    setPage(1);
                    setSelectedSavedView("");
                  },
                  options: [
                    {
                      value: "",
                      label: "All stages",
                    },
                    ...stages.map(value => ({
                      value,
                      label: value,
                    })),
                  ],
                },
              ]
            : []),

          ...(resource === candidates ? [
            { name: "candidateJob", label: "Compare by job", value: job, onChange: selectCandidateJob,
              options: [{ value: "", label: "All jobs" }, ...(options.data?.jobs ?? []).map(item => ({ value: item.id, label: item.name }))] },
            { name: "availability", label: "Availability", value: candidateFilters.availability || "", onChange: value => setCandidateFilter("availability", value),
              options: [{ value: "", label: "All availability" }, ...["Available", "Notice period", "Not available"].map(value => ({ value, label: value }))] },
            { name: "resume", label: "Resume / document", value: candidateFilters.has_resume || "", onChange: value => setCandidateFilter("has_resume", value),
              options: [{ value: "", label: "All candidates" }, { value: "true", label: "Has document on file" }, { value: "false", label: "No document on file" }] },
          ] : []),

          {
            name: "sort",
            label: "Sort records",
            value: sort,
            onChange: value => {
              setSort(value);
              setPage(1);
              setSelectedSavedView("");
            },
            options: [
              {
                value: "newest",
                label: "Newest first",
              },
              {
                value: "oldest",
                label: "Oldest first",
              },
              {
                value: "name",
                label: "Name A-Z",
              },
              {
                value: "-name",
                label: "Name Z-A",
              },
            ],
          },
        ]}
        onClear={clearAllFilters}
      >
        {resource === candidates && <>
          <label className="hf-filter-field">Skills<input value={candidateFilters.skill || ""} maxLength={200} onChange={event => setCandidateFilter("skill", event.target.value)} /></label>
          <label className="hf-filter-field">Talent category<input value={candidateFilters.category || ""} maxLength={300} onChange={event => setCandidateFilter("category", event.target.value)} /></label>
          <label className="hf-filter-field">Minimum experience<input type="number" min={0} max={100} step="0.01" value={candidateFilters.min_experience ?? ""} onChange={event => setCandidateFilter("min_experience", event.target.value)} /></label>
          <label className="hf-filter-field">Maximum experience<input type="number" min={0} max={100} step="0.01" value={candidateFilters.max_experience ?? ""} onChange={event => setCandidateFilter("max_experience", event.target.value)} /></label>
          {job && <label className="ats-check"><input type="checkbox" checked={candidateFilters.include_pool === "true"} onChange={event => setCandidateFilter("include_pool", String(event.target.checked))} /> Include candidates without an application for this job</label>}
        </>}
        <span role="status">{list.loading ? "Loading records…" : list.error ? "Results unavailable" : `${list.data?.total ?? 0} records`}</span>
      </FilterBar>

      {/* ACTIVE FILTER INDICATORS */}
      {resource === applications &&
        activeFilters.length > 0 && (
          <div className="ats-active-filters">
            <strong>Active filters:</strong>

            {activeFilters.map((filter, index) => (
              <button
                type="button"
                className="crm-secondary"
                key={`${filter.label}-${index}`}
                onClick={() => {
                  filter.clear();
                  setPage(1);
                  setSelectedSavedView("");
                }}
              >
                {filter.label} ×
              </button>
            ))}

            <button
              type="button"
              className="crm-secondary"
              onClick={clearAllFilters}
            >
              Clear all
            </button>
          </div>
        )}

      {list.loading && (
        <LoadingState
          message="Loading records…"
          compact
        />
      )}

      {list.error && (
        <div className="crm-panel">
          <ErrorState
            title="Unable to load records"
            message={list.error.message}
            onRetry={list.reload}
          />
        </div>
      )}

      {list.data &&
        !list.loading &&
        (board ? (
          <div className="crm-board ats-board">
            {stages
              .filter(value => !selectedStage || value === selectedStage)
              .map(stage => (
                <section key={stage}>
                  <h3>
                    <Status value={stage} />
                  </h3>

                  {records
                    .filter(row => row.stage === stage)
                    .map(row => (
                      <div
                        className="ats-board-card"
                        key={row.id}
                      >
                        <button
                          className="crm-text-button"
                          onClick={() => select(row)}
                        >
                          {row.name}
                        </button>

                        <span>
                          {display(row, "jobId")}
                        </span>

                        {stageControl(row)}
                      </div>
                    ))}

                  {!records.some(
                    row => row.stage === stage
                  ) && (
                    <p>No applications on this page.</p>
                  )}
                </section>
              ))}
          </div>
        ) : (
          <div className="crm-table-wrap">
            <table>
              <thead>
                <tr>
                  {tableColumns.map(([key, label]) => (
                    <th key={key}>{label}</th>
                  ))}

                  {resource === applications && canEdit && (
                    <th>Update stage</th>
                  )}
                </tr>
              </thead>

              <tbody>
                {records.map(row => (
                  <tr key={row.id}>
                    {tableColumns.map(([key]) => (
                      <td key={key}>
                        {key === "name" ? (
                          <button
                            className="crm-text-button"
                            onClick={() => select(row)}
                          >
                            {row.name}
                          </button>
                        ) : ["status", "stage", "candidateStatus"].includes(key) ? (
                          <Status value={row[key]} />
                        ) : (
                          display(row, key)
                        )}
                      </td>
                    ))}

                    {resource === applications &&
                      canEdit && (
                        <td>{stageControl(row)}</td>
                      )}
                  </tr>
                ))}

                {!records.length && (
                  <tr>
                    <td
                      colSpan={
                        tableColumns.length +
                        (resource === applications && canEdit
                          ? 1
                          : 0)
                      }
                    >
                      <EmptyState
                        title={`No matching ${resource.title.toLowerCase()}`}
                        description="Try adjusting your search or filters."
                        compact
                      />
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        ))}

      <Pagination
        page={page}
        totalPages={last}
        onPageChange={setPage}
        label="ATS record pages"
        total={resource === candidates ? list.data?.total : undefined}
        pageSize={resource === candidates ? list.data?.pageSize : undefined}
      />
    </>
  );
}

export function CandidatesPage() {
  return <RecordPage resource={candidates} />;
}

export function JobsPage() {
  return <RecordPage resource={jobs} />;
}

export function ApplicationsPage() {
  return <RecordPage resource={applications} />;
}

export function PipelinePage() {
  return <RecordPage resource={applications} board />;
}

export function InterviewsPage() {
  return <RecordPage resource={interviews} />;
}

export function ReferralsPage() {
  return <RecordPage resource={referrals} />;
}
