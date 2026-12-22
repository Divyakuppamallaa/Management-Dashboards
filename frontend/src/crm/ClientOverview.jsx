import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { BriefcaseBusiness, CalendarClock, Contact, Layers3 } from "lucide-react";
import { api } from "../api";
import { useCrm } from "./crmContext";
import { money, today } from "./format";
import { Status } from "./ui";

const pageSize = 5;
const pageParams = {
  contacts: "contactsPage", deals: "dealsPage", requirements: "requirementsPage",
  followUps: "followUpsPage", recentActivities: "activitiesPage",
};
const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
const join = values => values.filter(Boolean).join(" · ");
const lastPageOf = section => Math.max(1, Math.ceil(section.total / section.pageSize));
const dueLabel = (row, date) => !row.dueDate ? "No due date" : row.dueDate < date ? "Overdue" : row.dueDate === date ? "Today" : "Upcoming";
const recordLink = (collection, id, name) => id && name ? <Link to={`/crm/${collection}?record=${id}`}>{name}</Link> : null;

function overviewPath(companyId, pages, date) {
  const query = new URLSearchParams({ limit: pageSize, today: date });
  for (const [key, value] of Object.entries(pages)) if (value > 1) query.set(pageParams[key], value);
  return `/api/companies/${companyId}/overview?${query}`;
}

function useOverview(companyId, pages, date, revision) {
  const [attempt, setAttempt] = useState(0);
  const path = overviewPath(companyId, pages, date);
  const request = `${path}#${revision}#${attempt}`;
  const [result, setResult] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    api(path, { signal: controller.signal })
      .then(data => setResult({ request, data }))
      .catch(error => {
        if (!controller.signal.aborted) setResult(previous => ({ request, error, data: previous?.data }));
      });
    return () => controller.abort();
  }, [path, request]);

  return {
    data: result?.data,
    error: result?.request === request ? result.error : null,
    loading: result?.request !== request,
    retry: () => setAttempt(value => value + 1),
  };
}

function Pager({ section, busy, onPage }) {
  const last = lastPageOf(section);
  if (last <= 1) return null;
  return <div className="crm-pagination">
    <button className="crm-secondary" disabled={busy || section.page <= 1} onClick={() => onPage(section.page - 1)}>Previous</button>
    <span>Page {Math.min(section.page, last)} of {last}</span>
    <button className="crm-secondary" disabled={busy || section.page >= last} onClick={() => onPage(section.page + 1)}>Next</button>
  </div>;
}

function RecordList({ title, description, section, empty, allPath, allLabel, render, busy, onPage }) {
  return <section className="crm-panel" aria-busy={busy}>
    <div className="crm-panel-head"><div><h3>{title} <small>({section.total})</small></h3><p>{description}</p></div>
      <Link to={allPath}>{allLabel ?? `All ${title.toLowerCase()}`}</Link></div>
    {section.items.map(row => <div className="crm-list-row" key={row.id}>{render(row)}</div>)}
    {!section.items.length && <p className="crm-empty">{section.total ? "No records on this page." : empty}</p>}
    <Pager section={section} busy={busy} onPage={onPage} />
  </section>;
}

export default function ClientOverview({ company }) {
  const { revision } = useCrm();
  const [pages, setPages] = useState({});
  const [date] = useState(today);
  const overview = useOverview(company.id, pages, date, revision);
  const { data } = overview;
  const busy = overview.loading;
  const turn = key => page => setPages(current => ({ ...current, [key]: page }));

  // Records can be removed elsewhere while a later page is open: step back to the last page that exists.
  const outOfRange = !busy && data && Object.keys(pageParams).find(key => data[key].page > lastPageOf(data[key]));
  if (outOfRange && pages[outOfRange] !== lastPageOf(data[outOfRange])) {
    setPages(current => ({ ...current, [outOfRange]: lastPageOf(data[outOfRange]) }));
  }

  if (!data) {
    return <div className="crm-client-overview">
      <h2>Client overview</h2>
      {overview.error ? <div className="crm-panel" role="alert"><p>Could not load the client overview. {overview.error.message}</p>
        <button className="crm-secondary" onClick={overview.retry}>Try again</button></div>
        : <p role="status">Loading client overview…</p>}
    </div>;
  }

  const { contacts, deals, requirements, followUps, recentActivities, nextFollowUp } = data;
  const client = data.company;
  const metrics = [
    ["Contacts", contacts.total, plural(contacts.decisionMakers, "decision maker"), Contact, "blue"],
    ["Open deals", deals.summary.open, join([`${money(deals.summary.openValue)} in pipeline`,
      deals.summary.won && `${money(deals.summary.wonValue)} won`]), Layers3, "violet"],
    ["Active requirements", requirements.summary.active,
      `${plural(requirements.summary.openings, "opening")} · ${requirements.summary.hired} hired`, BriefcaseBusiness, "green"],
    ["Pending follow-ups", followUps.summary.pending, `${followUps.summary.overdue} overdue`, CalendarClock, "amber"],
  ];
  const { overdue, unscheduled } = followUps.summary;

  return <div className="crm-client-overview" aria-busy={busy}>
    <h2>Client overview</h2>
    <p><Status value={client.status} /> {join([client.owner ? `Account owner: ${client.owner}` : "No account owner", client.industry, client.location])}</p>
    {overview.error && <div className="crm-feedback" role="alert">Could not refresh the client overview. {overview.error.message}{" "}
      <button className="crm-secondary" onClick={overview.retry}>Try again</button></div>}
    <div className="crm-metrics">{metrics.map(([label, value, note, Icon, tone]) =>
      <article className="crm-panel crm-metric" key={label}><span className={`crm-icon crm-tone-${tone}`}><Icon size={19} aria-hidden="true" /></span>
        <span>{label}</span><strong>{value}</strong><small>{note}</small></article>)}</div>
    <section className="crm-panel">
      <div className="crm-panel-head"><div><h3>Next follow-up</h3><p>Earliest pending activity due today or later</p></div></div>
      {nextFollowUp ? <div className="crm-list-row">
        <span className="crm-icon crm-tone-amber"><CalendarClock size={17} aria-hidden="true" /></span>
        <div><Link to={`/crm/activities?record=${nextFollowUp.id}`}>{nextFollowUp.name}</Link>
          <small>{join([nextFollowUp.kind, nextFollowUp.owner || "Unassigned"])}
            {nextFollowUp.contactName && <> · {recordLink("contacts", nextFollowUp.contactId, nextFollowUp.contactName)}</>}</small></div>
        <Status value={dueLabel(nextFollowUp, data.today)} />
        <span>{join([nextFollowUp.dueDate, nextFollowUp.dueTime])}</span>
      </div> : <p className="crm-empty">No upcoming follow-up scheduled.</p>}
      {(overdue > 0 || unscheduled > 0) && <small>{join([
        overdue > 0 && `${plural(overdue, "pending activity is", "pending activities are")} overdue`,
        unscheduled > 0 && `${plural(unscheduled, "pending activity has", "pending activities have")} no due date`,
      ])}.</small>}
    </section>
    <div className="crm-grid">
      <RecordList title="Contacts" description="People at this client" section={contacts} allPath="/crm/contacts"
        busy={busy} onPage={turn("contacts")} empty="No contacts for this client yet." render={row => <>
          <div><Link to={`/crm/contacts?record=${row.id}`}>{row.name}</Link>
            <small>{join([row.role, row.email, row.phone]) || "No contact details"}</small></div>
          {row.decisionMaker === "Yes" && <Status value="Decision maker" />}
          {row.primary === "Yes" && <Status value="Primary" />}
        </>} />
      <RecordList title="Deals" description={`${money(deals.summary.totalValue)} total · ${money(deals.summary.weightedValue)} weighted open pipeline`}
        section={deals} allPath="/crm/deals" busy={busy} onPage={turn("deals")} empty="No deals for this client yet." render={row => <>
          <div><Link to={`/crm/deals?record=${row.id}`}>{row.name}</Link>
            <small>{join([row.amount != null ? money(row.amount) : "No value", row.probability != null && `${row.probability}%`,
              row.closeDate && `Close ${row.closeDate}`])}
              {row.contactName && <> · {recordLink("contacts", row.contactId, row.contactName)}</>}</small></div>
          <Status value={row.stage} />
        </>} />
      <RecordList title="Staffing requirements" description={`${plural(requirements.summary.openings, "open position")} across active requirements`}
        section={requirements} allPath="/crm/requirements" busy={busy} onPage={turn("requirements")}
        empty="No staffing requirements for this client yet." render={row => <>
          <div><Link to={`/crm/requirements?record=${row.id}`}>{row.name}</Link>
            <small>{join([plural(row.openings, "opening"), row.department, row.location])}
              {row.dealName && <> · {recordLink("deals", row.dealId, row.dealName)}</>}
              {row.job && <> · <Link to={`/crm/jobs?job=${row.job.id}`}>ATS job: {row.job.progress.hired}/{row.job.openings} filled</Link></>}</small></div>
          <Status value={row.status} />
        </>} />
      <RecordList title="Pending follow-ups" description="Open and in-progress activities by due date" section={followUps}
        allPath="/crm/activities" allLabel="All activities" busy={busy} onPage={turn("followUps")}
        empty="No pending follow-ups for this client." render={row => <>
          <div><Link to={`/crm/activities?record=${row.id}`}>{row.name}</Link>
            <small>{join([row.kind, row.status, row.owner || "Unassigned", join([row.dueDate, row.dueTime])])}
              {row.contactName && <> · {recordLink("contacts", row.contactId, row.contactName)}</>}</small></div>
          <Status value={dueLabel(row, data.today)} />
        </>} />
      <RecordList title="Recent activity" description="Completed calls, meetings and tasks" section={recentActivities}
        allPath="/crm/activities" allLabel="All activities" busy={busy} onPage={turn("recentActivities")}
        empty="No completed activity for this client yet." render={row => <>
          <div><Link to={`/crm/activities?record=${row.id}`}>{row.name}</Link>
            <small>{join([row.kind, row.owner || "Unassigned", row.outcome])}
              {row.contactName && <> · {recordLink("contacts", row.contactId, row.contactName)}</>}
              {row.dealName && <> · {recordLink("deals", row.dealId, row.dealName)}</>}</small></div>
          <span>{(row.completedAt || row.dueDate || "").slice(0, 10)}</span>
        </>} />
    </div>
  </div>;
}
