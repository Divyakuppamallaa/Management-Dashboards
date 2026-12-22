import { ErrorState } from "../components/shared/ErrorState";
import { EmptyState } from "../components/shared/EmptyState";
import { LoadingState } from "../components/shared/LoadingState";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Plus } from "lucide-react";
import { useCrm } from "./crmContext";
import { RefreshRecords, Status } from "./ui";
import { followupGroups, leadSources } from "./dashboardSummary";
import { linkedJobForRequirement, money, progress, today } from "./format";
import { admins, useAuth } from "../session";
import { Feedback } from "../Auth";
import { formValues, useAction } from "../hooks";
import LeadConversionReview from "./LeadConversionReview";
import { CompanyRegistration } from "./CompanyRegistration";
import { CompanyRegistrationTabs } from "./CompanyVerification";
import { readRegistrationForm } from "./companyRegistrationData";
import ClientOverview from "./ClientOverview";
import { useRecordList } from "./useRecordList";
import { FilterBar } from "../components/shared/FilterBar";
import { Pagination } from "../components/shared/Pagination";

const columns = {
  leads: ["name", "companyId", "owner", "stage", "priority", "followUp"],
  companies: ["name", "industry", "location", "owner", "status"],
  contacts: ["name", "companyId", "role", "email", "phone", "status"],
  deals: ["name", "companyId", "amount", "stage", "probability", "closeDate"],
  activities: ["name", "companyId", "kind", "owner", "dueDate", "status"],
  requirements: ["name", "companyId", "openings", "owner", "status"],
};
const singulars = { companies: "company", leads: "lead", deals: "deal", contacts: "contact", activities: "activity", requirements: "requirement" };
const pipeline = ["Discovery", "Qualified", "Proposal Sent", "Negotiation", "Won", "Lost"];

const staffingMetrics = stats => [
  ["Total openings", stats.totalOpenings],
  ["Filled openings", stats.filledOpenings],
  ["Remaining openings", stats.remainingOpenings],
  ["Applications", stats.applicants],
  ["Interviews", stats.interviews],
  ["Offers", stats.offers],
  ["Hired", stats.hired],
];

function RequirementStaffing({ job }) {
  if (!job) return <p className="crm-empty" role="status">No ATS job is linked to this requirement yet.</p>;
  const stats = progress(job);
  return <section className="crm-panel crm-editor" aria-label="ATS staffing progress">
    <div className="crm-panel-head"><div><h3>ATS staffing progress</h3>
      <p><Link to={`/crm/jobs?job=${job.id}`}>{job.name || "Untitled job"}</Link></p>
      <small>ATS job ID: {job.id || "Unavailable"}</small>
    </div><Status value={job.status} /></div>
    <div className="crm-metrics">{staffingMetrics(stats).map(([label, value]) =>
      <article className="crm-panel crm-metric" key={label}><span>{label}</span><strong>{value}</strong></article>)}</div>
  </section>;
}

function RequirementStaffingSummary({ job }) {
  if (!job) return <span>No ATS job linked</span>;
  const stats = progress(job);
  return <>
    <p><Link to={`/crm/jobs?job=${job.id}`}>{job.name || "Untitled job"}</Link></p>
    <small>ATS job ID: {job.id || "Unavailable"}</small>
    <p>{stats.totalOpenings} total Â· {stats.filledOpenings} filled Â· {stats.remainingOpenings} remaining</p>
    <p>{stats.applicants} applications Â· {stats.interviews} interviews Â· {stats.offers} offers Â· {stats.hired} hired</p>
  </>;
}

function Field({ field, record, records, company, index, onCompany, collection }) {
  const [key, label, type = "text"] = field;
  const rows = records[type];
  const options = Array.isArray(type) ? type.map(item => [item, item])
    : Array.isArray(rows) ? rows.filter(row => type === "companies" || row.companyId === company).map(row => [row.id, row.name]) : null;
  const value = record[key] ?? "";
  const lockedCompany = key === "companyId" && Boolean(record.id && record.companyId);
  const required = index === 0 || (type === "openings" && collection === "requirements") || (key === "companyId" && collection !== "leads")
    || (collection === "requirements" && ["department", "description", "owner"].includes(key));
  const formats = { money: "number", percent: "number", openings: "number", years: "number" };
  const inputType = formats[type] ?? type;
  return <label className={type === "textarea" ? "crm-wide" : ""}>
    {label}{required && " *"}
    {options ? <select name={key} required={required} defaultValue={value}
      key={key === "companyId" ? key : company + key} onChange={key === "companyId" ? event => onCompany(event.target.value) : undefined}
      disabled={lockedCompany || (Array.isArray(rows) && type !== "companies" && !company) || (key === "stage" && value === "Converted")}>
      <option value="">Select {label.toLowerCase()}</option>
      {value === "Converted" && key === "stage" && <option>Converted</option>}
      {options.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select> : type === "textarea" ? <textarea name={key} defaultValue={value} required={required} maxLength={20000} rows={3} />
      : <input name={key} type={inputType} defaultValue={value} required={required}
        min={type === "openings" ? 1 : inputType === "number" ? 0 : undefined}
        max={{ percent: 100, years: 100, openings: 10000, money: 999999999999.99 }[type]}
        maxLength={inputType === "text" ? (index === 0 || ["companyName", "contactName"].includes(key) ? 200 : 300) : undefined}
        step={["money", "years"].includes(type) ? ".01" : undefined} />}
    {lockedCompany && <input type="hidden" name={key} value={value} />}
  </label>;
}

export default function RecordDashboard({ collection, title, description, fields, board }) {
  const crm = useCrm();
  const { user } = useAuth();
  const showRegistration = collection === "companies" && admins.includes(user.role);
  const { records } = crm;
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState(null);
  const [converting, setConverting] = useState(null);
  const [company, setCompany] = useState("");
  const [search, setSearch] = useState("");
  const status = params.get(collection === "deals" ? "stage" : "status") || "";
  const source = collection === "leads" ? params.get("source") || "" : "";
  const followup = collection === "activities" ? params.get("followup") || "" : "";
  const changeFilter = (key, value) => {
    setParams(previous => { const next = new URLSearchParams(previous); if (value) next.set(key, value); else next.delete(key); return next; });
    setPage(1);
  };
  const [kanban, setKanban] = useState(Boolean(board));
  const action = useAction();
  const [sort, setSort] = useState("newest");
  const [page, setPage] = useState(1);
  const rows = records[collection];
  const list = useRecordList(collection, {
    search, status, source, followup, date: today(), sort, page, kanban, revision: crm.revision, refreshing: crm.refreshing, workspaceRows: rows,
  });
  const busy = action.busy || crm.refreshing || list.loading;
  const pageRows = list.data?.items ?? [];
  const lastPage = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.pageSize)) : 1;
  const currentPage = list.data?.page ?? page;
  const singular = singulars[collection];
  const statusKey = ["leads", "deals"].includes(collection) ? "stage" : "status";
  const statusOptions = collection === "requirements"
    ? ["Draft", "Pending Approval", "Approved", "On Hold", "Cancelled", "Sent to ATS"]
    : fields.find(([key]) => key === statusKey)?.[2] ?? [];
  const statuses = [...new Set([...statusOptions, ...rows.map(row => row[statusKey]).filter(Boolean)])];
  const recordId = params.get("record");
  const active = pageRows.find(row => row.id === recordId) ?? rows.find(row => row.id === recordId);
  const columnFields = columns[collection].map(key => fields.find(field => field[0] === key) ?? [key, "Status"]);
  const jobFor = row => linkedJobForRequirement(row, records.jobs);
  const newRecord = { owner: records.settings.owner, ...(collection === "requirements" && { openings: 1 }) };
  const openEditor = row => {
    setCompany(row.companyId ?? "");
    setEditing(row);
    action.clear();
    if (params.has("new")) setParams({}, { replace: true });
    window.scrollTo({ top: 0 });
  };
  const openDetail = row => {
    changeFilter("record", row.id);
    window.scrollTo({ top: 0 });
  };

  function display(row, key, type) {
    const value = row[key];
    if (key === "companyId" && !value) return row.companyName || "â€”";
    if (value == null || value === "") return "â€”";
    if (type === "money") return money(value);
    if (type === "percent") return value + "%";
    return (Array.isArray(records[type]) && records[type].find(item => item.id === value)?.name) || String(value);
  }

  async function saveForm(event) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const registration = showRegistration && form.elements.namedItem("reg-gstin") ? readRegistrationForm(form) : null;
    const values = formValues(form);
    if (statusKey === "stage" && !values.stage) values.stage = currentEditor.stage ?? (collection === "deals" ? "Discovery" : "New");
    for (const key of ["kind", "status"]) if (values[key] === null) delete values[key];
    if (await action.run(async () => {
      if (!values.name) throw new Error("Enter a name or subject.");
      if (values.stage === "Disqualified" && !values.disqualificationReason) throw new Error("Enter a disqualification reason.");
      if (values.stage === "Lost" && !values.lostReason) throw new Error("Choose a lost reason.");
      if (collection === "requirements") {
        if (!values.department || !values.description || !values.owner) throw new Error("Enter a department, job description and assigned recruiter.");
        for (const field of ["experience", "salary"]) {
          const min = values[`${field}Min`];
          const max = values[`${field}Max`];
          if (min !== null && max !== null && Number(min) > Number(max)) {
            throw new Error(`Maximum ${field} must be at least the minimum.`);
          }
        }
      }
      if (registration) await crm.saveRegisteredCompany(currentEditor.id, values, registration);
      else await crm.save(collection, currentEditor.id, values);
    }, "Record saved.")) {
      setEditing(null);
      if (params.has("new")) setParams({}, { replace: true });
    }
  }

  const currentEditor = editing ?? (params.has("new") ? newRecord : null);
  const deletable = row => collection !== "requirements" || ["Draft", "Cancelled"].includes(row.status);
  const editable = row => collection !== "requirements" || ["Draft", "On Hold"].includes(row.status);

  function rowActions(row) {
    const job = collection === "requirements" && jobFor(row);
    return <div className="crm-actions">
      {editable(row) && <button className="crm-secondary" disabled={busy} onClick={() => openEditor(row)}>Edit</button>}
      {collection === "leads" && row.stage === "Qualified" && <button disabled={busy} onClick={() => { setConverting(row); action.clear(); window.scrollTo({ top: 0 }); }}>Convert lead</button>}
      {collection === "activities" && row.status !== "Done" && <button disabled={busy} onClick={() => action.run(() => crm.save(collection, row.id, { status: "Done" }), "Activity completed.")}>Complete</button>}
      {collection === "requirements" && <>
        {row.status === "Draft" && <button disabled={busy} onClick={() => action.run(() => crm.moveRequirement(row.id, "Pending Approval"), "Submitted for approval.")}>Submit for approval</button>}
        {row.status === "Pending Approval" && admins.includes(user.role) && <button disabled={busy} onClick={() => action.run(() => crm.moveRequirement(row.id, "Approved"), "Requirement approved.")}>Approve</button>}
        {row.status === "Approved" && !job && <button disabled={busy} onClick={() => action.run(() => crm.createJob(row.id), "ATS draft job created.")}>Create ATS Job</button>}
        {row.status === "Approved" && <button className="crm-secondary" disabled={busy} onClick={() => action.run(() => crm.moveRequirement(row.id, "On Hold"), "Requirement placed on hold.")}>Put on hold</button>}
        {["Pending Approval", "Approved", "On Hold"].includes(row.status) && <button className="crm-secondary" disabled={busy} onClick={() => action.run(() => crm.moveRequirement(row.id, "Draft"), "Moved to draft.")}>Return to draft</button>}
        {["Draft", "On Hold"].includes(row.status) && <button className="crm-secondary" disabled={busy} onClick={() => {
          if (window.confirm(`Cancel ${row.name}?`)) action.run(() => crm.moveRequirement(row.id, "Cancelled"), "Requirement cancelled.");
        }}>Cancel requirement</button>}
        {job && <Link className="crm-button" to={`/crm/jobs?job=${job.id}`}>View ATS Job</Link>}
      </>}
    </div>;
  }

  return <>
    <header className="crm-heading"><div><h1>{title}</h1><p>{description}</p></div>
      <div className="crm-actions">
        <RefreshRecords disabled={busy} />
        <button disabled={busy} onClick={() => openEditor(newRecord)}><Plus size={16} /> Add {singular}</button>
      </div>
    </header>
    {!currentEditor && <Feedback notice={action.notice} />}
    {currentEditor && <section className="crm-panel crm-editor">
      <h2>{currentEditor.id ? "Edit" : "New"} {singular}</h2>
      <Feedback notice={action.notice} />
      <form className="crm-form" key={currentEditor.id ?? "new"} onSubmit={saveForm}>
        {fields.map((field, index) => <Field key={field[0]} {...{ field, index, records, company, collection }} record={currentEditor} onCompany={setCompany} />)}
        {showRegistration && <CompanyRegistration id={currentEditor.id} registration={records.companyRegistrations?.[currentEditor.id]} />}
        <div className="crm-actions"><button type="submit" disabled={busy}>Save {singular}</button>
          <button type="button" className="crm-secondary" onClick={() => { setEditing(null); action.clear(); setParams({}, { replace: true }); }}>Cancel</button></div>
      </form>
    </section>}
    {collection === "leads" && converting && <LeadConversionReview key={converting.id} lead={converting} records={records} busy={busy}
      onClose={() => setConverting(null)} onConfirm={async matches => {
        if (await action.run(() => crm.convert(converting, matches), "Lead converted. Open Deals & Pipeline to view the linked deal.")) setConverting(null);
      }} />}
    {active && <section className="crm-panel crm-editor">
      <div className="crm-heading"><div><h2>{active.name}</h2><small>{active.id}</small></div>
        <button className="crm-secondary" onClick={() => changeFilter("record", "")}>Close details</button></div>
      <dl className="crm-details">{fields.map(([key, label, type]) => <div key={key}><dt>{label}</dt><dd>{display(active, key, type)}</dd></div>)}</dl>
      {showRegistration && <CompanyRegistrationTabs key={active.id} companyId={active.id}
        registration={records.companyRegistrations?.[active.id]} revision={crm.revision} disabled={busy} />}
      {collection === "companies" && <ClientOverview company={active} key={active.id} />}
      {collection === "requirements" && active.approvedBy && <p>Approved by {active.approvedBy} Â· {active.approvedAt}</p>}
      {collection === "requirements" && <RequirementStaffing job={jobFor(active)} />}
      {rowActions(active)}
      {deletable(active) && <button className="crm-danger" disabled={busy} onClick={async () => {
        if (window.confirm(`Delete ${active.name}?`) && await action.run(() => crm.remove(collection, active.id), "Record deleted.")) changeFilter("record", "");
      }}>Delete {singular}</button>}
    </section>}
    <FilterBar
      search={search}
      searchLabel={`Search ${title}`}
      searchPlaceholder={`Search ${title.toLowerCase()}...`}
      searchMaxLength={200}
      onSearchChange={value => {
        setSearch(value);
        setPage(1);
      }}
      filters={[
        {
          name: "status",
          label: "Filter by status",
          value: status,
          options: [
            { value: "", label: "All statuses" },
            ...statuses.map(item => ({
              value: item,
              label: item
            }))
          ],
          onChange: value => {
            changeFilter(collection === "deals" ? "stage" : "status", value);
            setPage(1);
          }
        },
        ...(collection === "leads" ? [{
          name: "source",
          label: "Filter by source",
          value: source,
          options: [
            { value: "", label: "All sources" },
            ...[...new Set([...leadSources, "Unspecified", ...rows.map(row => row.source).filter(Boolean)])]
              .map(value => ({ value, label: value }))
          ],
          onChange: value => changeFilter("source", value),
        }] : []),
        ...(collection === "activities" ? [{
          name: "followup",
          label: "Filter by follow-up",
          value: followup,
          options: [
            { value: "", label: "All follow-ups" },
            ...followupGroups.map(value => ({ value, label: value }))
          ],
          onChange: value => changeFilter("followup", value),
        }] : []),
        {
          name: "sort",
          label: "Sort records",
          value: sort,
          options: [
            { value: "newest", label: "Newest first" },
            { value: "oldest", label: "Oldest first" },
            { value: "name", label: "Name A-Z" }
          ],
          onChange: value => {
            setSort(value);
            setPage(1);
          }
        }
      ]}
      onClear={() => {
        setSearch("");
        const next = new URLSearchParams(params);
        for (const key of ["status", "stage", "source", "followup"]) next.delete(key);
        setParams(next, { replace: true });
        setSort("newest");
        setPage(1);
      }}
    >
      {board && <button
        type="button"
        className="crm-secondary"
        onClick={() => setKanban(value => !value)}
      >
        {kanban ? "Table view" : "Pipeline view"}
      </button>}
      {list.data && <span>{list.data.total} records</span>}
    </FilterBar>
{list.loading ? <LoadingState message="Loading records..." /> : list.error
      ? <ErrorState
        title="Unable to load records"
        message={list.error.message}
      />
      : kanban ? <div className="crm-board" tabIndex={0} role="region" aria-label="Deals pipeline">{[...new Set([...pipeline, ...pageRows.map(row => row.stage).filter(Boolean)])].filter(stage => !status || status === stage).map(stage => {
      const stageRows = pageRows.filter(row => row.stage === stage);
      return <section key={stage}><h3><Status value={stage} /> <small>{stageRows.length}</small></h3>
        <p>{money(stageRows.reduce((sum, row) => sum + Number(row.amount || 0), 0))}</p>
        {stageRows.map(row => <button className="crm-deal-card" key={row.id} onClick={() => openDetail(row)}><strong>{row.name}</strong><span>{records.companies.find(company => company.id === row.companyId)?.name}</span><b>{money(row.amount)}</b></button>)}
      </section>;
    })}</div> : <div className="crm-table-wrap" tabIndex={0} role="region" aria-label={`${title} table`}>
      <table><thead><tr>{columnFields.map(([key, label]) => <th key={key}>{label}</th>)}{collection === "requirements" && <th>ATS progress</th>}<th>Actions</th></tr></thead>
        <tbody>{pageRows.map(row => <tr key={row.id}>{columnFields.map(([key, , type]) => <td key={key}>
          {key === "name" ? <button className="crm-text-button" onClick={() => openDetail(row)}>{row.name}</button>
            : ["stage", "status", "priority"].includes(key) ? <Status value={row[key]} /> : display(row, key, type)}
        </td>)}
        {collection === "requirements" && <td><RequirementStaffingSummary job={jobFor(row)} /></td>}
        <td>{rowActions(row)}</td></tr>)}
        {!pageRows.length && <tr><td colSpan={columnFields.length + (collection === "requirements" ? 2 : 1)}><EmptyState
          title="No matching records"
          description="Try adjusting your search or filters."
          compact
        /></td></tr>}
        </tbody>
      </table>
    </div>}
    {!kanban && (
      <Pagination
        page={currentPage}
        totalPages={lastPage}
        onPageChange={setPage}
        disabled={busy}
        label={`${title} pages`}
      />
    )}
  </>;
}
