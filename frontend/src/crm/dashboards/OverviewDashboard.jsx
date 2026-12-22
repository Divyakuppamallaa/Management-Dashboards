import { EmptyState } from "../../components/shared/EmptyState";
import { Link } from "react-router-dom";
import { ArrowRight, BriefcaseBusiness, CalendarDays, CheckCircle2, IndianRupee, Plus, Target } from "lucide-react";
import { useCrm } from "../crmContext";
import { RefreshRecords, Status } from "../ui";
import { money, progress, today } from "../format";

import { useData } from "../../hooks";

function SummaryChart({ groups, total, path, filter }) {
  const max = Math.max(1, ...groups.map(([, count]) => count));
  return <><div className="crm-chart crm-summary-chart">{groups.map(([label, count]) =>
    <Link key={label} to={`${path}?${new URLSearchParams({ [filter]: label })}`}><span>{label}</span><div className="crm-track"><i style={{ width: `${count / max * 100}%` }} /></div><b>{count}</b></Link>)}</div>
    <p>Total: {total} {total === 0 && "Â· No records yet"}</p></>;
}
export default function OverviewDashboard() {
  const { records, revision } = useCrm();
  const date = today();
  const summary = useData(`/api/crm/dashboard-summary?as_of=${date}&revision=${revision}`);
  const openDeals = records.deals.filter(row => !["Won", "Lost"].includes(row.stage));
  const won = records.deals.filter(row => row.stage === "Won");
  const booked = won.filter(row => (row.actualCloseDate || row.closeDate)?.startsWith(date.slice(0, 7))).reduce((n, row) => n + Number(row.agreedAmount ?? row.amount ?? 0), 0);
  const open = records.jobs.filter(row => row.status === "Active");
  const due = records.activities.filter(row => row.status !== "Done").sort((a, b) => (a.dueDate || "9999").localeCompare(b.dueDate || "9999"));
  const overdue = due.filter(row => row.dueDate && row.dueDate < date);
  const reminders = due.filter(row => (row.reminder || row.dueDate) && (row.reminder || row.dueDate) <= date);
  const leadsInProgress = records.leads.filter(row => ["Contacted", "Qualified", "Demo Scheduled"].includes(row.stage)).length;
  const converted = records.leads.filter(row => row.stage === "Converted").length;
  const conversion = records.leads.length ? Math.round(converted / records.leads.length * 100) : 0;
  const scheduledMeetings = due.filter(row => ["Meeting", "Demo"].includes(row.kind) && row.dueDate && row.dueDate >= date).length;
  const recent = records.activities.filter(row => row.status === "Done")
    .sort((a, b) => (b.completedAt || b.dueDate || "").localeCompare(a.completedAt || a.dueDate || ""));
  const totalHired = records.jobs.reduce((n, job) => n + progress(job).hired, 0);
  const metrics = [
    ["Total leads", records.leads.length, `${records.leads.filter(row => row.stage === "Qualified").length} qualified prospects`, Target, "blue"],
    ["Open pipeline", money(openDeals.reduce((n, row) => n + Number(row.amount || 0), 0)), `${openDeals.length} active deals`, IndianRupee, "violet"],
    ["Pending activities", due.length, `${overdue.length} overdue Â· ${reminders.length} reminders due`, CalendarDays, "amber"],
    ["Active ATS jobs", open.length, `${totalHired} confirmed hires across linked jobs`, BriefcaseBusiness, "green"],
  ];
  const target = Number(records.settings.monthlyTarget);
  const ratio = target ? Math.round(booked / target * 100) : 0;
  const stageCount = stage => records.deals.filter(row => row.stage === stage).length;
  const dealGroups = summary.data?.dealStages.map(row => [row.stage, row.count]) ?? [];
  const sourceGroups = summary.data?.leadSources.map(row => [row.source, row.count]) ?? [];
  const quickStats = [
    ["Lead conversion", `${conversion}%`], ["Leads in progress", leadsInProgress], ["Scheduled meetings & demos", scheduledMeetings],
    ["Openings across linked jobs", records.jobs.reduce((count, job) => count + Number(job.openings), 0)],
  ];
  return <>
    <header className="crm-heading"><div><h1>CRM Overview</h1><p>Track client relationships, sales performance and hiring progress.</p></div>
      <div className="crm-actions"><RefreshRecords /><Link className="crm-button" to="/crm/leads?new=1"><Plus size={17} /> New lead</Link></div>
    </header>
    <div className="crm-metrics">{metrics.map(([label, value, note, Icon, tone]) =>
      <article className="crm-panel crm-metric" key={label}><span className={`crm-icon crm-tone-${tone}`}><Icon size={19} /></span>
        <span>{label}</span><strong>{value}</strong><small>{note}</small></article>)}</div>
    <div className="crm-quick-stats">{quickStats.map(([label, value]) =>
      <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
    {summary.loading && <p role="status">Loading CRM summary…</p>}
    {summary.error && <p role="alert">Could not load CRM summary. <button onClick={summary.reload}>Retry</button></p>}
    <div className="crm-grid">
      <section className="crm-panel"><div className="crm-panel-head"><div><h2>Deal pipeline</h2><p>Opportunities by sales stage</p></div><Link to="/crm/deals">View pipeline <ArrowRight size={14} /></Link></div>
        {summary.data && <SummaryChart groups={dealGroups} total={summary.data.totalDeals} path="/crm/deals" filter="stage" />}
      </section>
      <section className="crm-panel"><div className="crm-panel-head"><div><h2>Leads by source</h2><p>Lead acquisition channels</p></div><Link to="/crm/leads">View leads <ArrowRight size={14} /></Link></div>{summary.data && <SummaryChart groups={sourceGroups} total={summary.data.totalLeads} path="/crm/leads" filter="source" />}</section>
      <section className="crm-panel"><div className="crm-panel-head"><div><h2>Monthly sales target</h2><p>Booked revenue this month</p></div><span className="crm-icon crm-tone-green"><CheckCircle2 size={19} /></span></div>
        <div className="crm-target"><strong>{money(booked)}</strong><span>of {money(target)}</span></div>
        <div className="crm-track"><i style={{ width: `${Math.min(100, ratio)}%` }} /></div>
        <p className="crm-target-caption">{ratio}% achieved <span>{won.length} won Â· {stageCount("Lost")} lost</span></p>
        <Link to="/crm/reports">View reports <ArrowRight size={14} /></Link>
      </section>
      <section className="crm-panel"><div className="crm-panel-head"><div><h2>Pending follow-ups</h2><p>Calls, meetings and open tasks</p></div><Link to="/crm/activities">View activities <ArrowRight size={14} /></Link></div>
        <div className="crm-followup-groups">{summary.data?.followUpGroups.map(({group, count}) => <Link key={group} to={`/crm/activities?followup=${group}`}><strong>{count}</strong><span>{group}</span></Link>)}</div>
        {summary.data && <p>Total pending: {summary.data.totalPendingFollowUps}</p>}
        {due.slice(0, 4).map(row => <div className="crm-list-row" key={row.id}><span className="crm-icon crm-tone-blue"><CalendarDays size={17} /></span><div><Link to={`/crm/activities?record=${encodeURIComponent(row.id)}`}>{row.name}</Link><small>{row.kind} Â· {row.owner}</small></div><Status value={row.dueDate === date ? "Today" : row.dueDate || "Unscheduled"} /></div>)}
        {!due.length && <EmptyState title="No pending activities." compact />}
      </section>
      <section className="crm-panel"><div className="crm-panel-head"><div><h2>Hiring progress</h2><p>{records.requirements.filter(row => row.status === "Pending Approval").length} requirements awaiting approval</p></div><Link to="/crm/requirements">View requirements <ArrowRight size={14} /></Link></div>
        {records.jobs.slice(0, 4).map(job => <div className="crm-list-row" key={job.id}><span className="crm-icon crm-tone-violet"><BriefcaseBusiness size={17} /></span><div><Link to={`/crm/jobs?job=${job.id}`}>{job.name}</Link><small>{progress(job).hired} of {job.openings} openings filled</small></div><Status value={job.status} /></div>)}
        {!records.jobs.length && <EmptyState title="No linked jobs yet." compact />}
      </section>
    </div>
    <section className="crm-panel"><div className="crm-panel-head"><div><h2>Recent activity</h2><p>Completed calls, meetings and tasks</p></div><Link to="/crm/activities">Open activity log <ArrowRight size={14} /></Link></div>
      {recent.slice(0, 4).map(row => <div className="crm-list-row" key={row.id}><span className="crm-icon crm-tone-green"><CheckCircle2 size={17} /></span><div><strong>{row.name}</strong><small>{row.kind} Â· {row.owner || "Unassigned"}</small></div><span>{(row.completedAt || row.dueDate || "").slice(0, 10)}</span></div>)}
      {!recent.length && <EmptyState title="No completed activity yet." compact />}
    </section>
  </>;
}
