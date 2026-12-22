import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, Bell, BriefcaseBusiness, Building2, CalendarCheck2, CalendarDays, ClipboardList, Columns3,
  Hourglass, RotateCcw, ShieldCheck, UserCheck, Users, UsersRound,
} from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { EmptyState } from "../components/shared/EmptyState";
import { useData } from "../hooks";
import { admins, roleNames, useAuth } from "../session";
import { Dropdown, LoadStatus } from "./HrControls";
import { formatAtsCalendarDate, formatAtsDate } from "./hrState";
import { datePresets, getRange } from "./dateRange";
import "./managementDashboard.css";

// Validated categorical palette, assigned in fixed order (never cycled).
const series = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const stageColor = Object.fromEntries(["Applied", "Screening", "Interview", "Offer", "Hired", "Rejected", "Withdrawn"]
  .map((stage, index) => [stage, series[index]]));
const grid = "#e2e8f0";
const axis = { fontSize: 12, fill: "#52647e" };
const number = new Intl.NumberFormat();
const percent = value => value === null || value === undefined ? "—" : `${value}%`;

const titles = {
  SUPER_ADMIN: ["Organization Dashboard", "Organization-wide users, jobs, applications, interviews and hires."],
  ADMIN: ["Administration Dashboard", "Recruitment operations and user accounts within your administrative access."],
  HR_MANAGER: ["HR Recruitment Dashboard", "Pipeline, interviews, recruiter workload and hiring trends across the organization."],
  HIRING_MANAGER: ["Hiring Manager Dashboard", "Progress, interviews and pending decisions for the jobs assigned to you."],
  RECRUITER: ["Recruiter Dashboard", "Recruitment activity, interviews and hires, with your own performance."],
};

function Panel({ title, description, action, className = "", children }) {
  return <section className={`crm-panel md-panel ${className}`}>
    <div className="crm-panel-head"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>
    {children}
  </section>;
}

function Kpi({ label, value, note, icon: Icon, tone = "blue", to }) {
  const body = <><span className={`crm-icon crm-tone-${tone}`}><Icon size={19} aria-hidden="true" /></span>
    <span>{label}</span><strong>{typeof value === "number" ? number.format(value) : value}</strong>
    {note && <small>{note}</small>}</>;
  return to ? <Link className="crm-panel crm-metric md-kpi" to={to}>{body}</Link>
    : <article className="crm-panel crm-metric md-kpi">{body}</article>;
}

function Empty({ children }) {
  return <p className="hr-chart-empty">{children}</p>;
}

function DataTable({ caption, columns, rows, empty }) {
  if (!rows.length) return <Empty>{empty}</Empty>;
  return <div className="crm-table-wrap md-table" tabIndex={0} role="region" aria-label={caption}><table>
    <caption className="md-sr-only">{caption}</caption>
    <thead><tr>{columns.map(([label, , numeric]) => <th key={label} className={numeric ? "md-num" : undefined}>{label}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={row.id ?? row.key ?? index}>
      {columns.map(([label, render, numeric]) => <td key={label} className={numeric ? "md-num" : undefined}>{render(row)}</td>)}
    </tr>)}</tbody>
  </table></div>;
}

function TrendChart({ rows, interval, displayDate }) {
  if (!rows.some(row => row.applications || row.interviews || row.hires)) {
    return <Empty>No applications, interviews or hires in this period.</Empty>;
  }
  const label = value => interval === "day" ? displayDate(value) : value;
  const data = rows.map(row => ({ ...row, label: label(row.period) }));
  return <>
    <div className="md-chart" aria-hidden="true"><ResponsiveContainer width="100%" height={260}>
      <LineChart data={data} margin={{ top: 10, right: 18, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke={grid} />
        <XAxis dataKey="label" tick={axis} tickLine={false} axisLine={{ stroke: grid }} minTickGap={24} />
        <YAxis width={34} allowDecimals={false} tick={axis} tickLine={false} axisLine={false} />
        <Tooltip />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
        {[["applications", "Applications"], ["interviews", "Interviews"], ["hires", "Confirmed hires"]].map(([key, name], index) =>
          <Line key={key} type="monotone" dataKey={key} name={name} stroke={series[index]} strokeWidth={2}
            dot={data.length <= 31 ? { r: 3 } : false} activeDot={{ r: 5 }} isAnimationActive={false} />)}
      </LineChart>
    </ResponsiveContainer></div>
    <details className="md-details"><summary>Show trend data</summary>
      <DataTable caption="Trend data" rows={data.filter(row => row.applications || row.interviews || row.hires)} empty="No data." columns={[
        [interval === "day" ? "Date" : "Month", row => row.label],
        ["Applications", row => row.applications, true], ["Interviews", row => row.interviews, true],
        ["Confirmed hires", row => row.hires, true],
      ]} />
    </details>
  </>;
}

function PipelineDonut({ rows, total }) {
  if (!total) return <Empty>No applications in this period.</Empty>;
  const visible = rows.filter(row => row.count);
  return <div className="md-donut">
    <div className="md-donut-chart" aria-hidden="true"><ResponsiveContainer width="100%" height={210}>
      <PieChart>
        <Pie data={visible} dataKey="count" nameKey="name" innerRadius="62%" outerRadius="92%" paddingAngle={visible.length > 1 ? 2 : 0}
          stroke="#fff" strokeWidth={2} isAnimationActive={false}>
          {visible.map(row => <Cell key={row.name} fill={stageColor[row.name]} />)}
        </Pie>
        <Tooltip formatter={value => [`${value} (${Math.round(100 * value / total)}%)`, "Applications"]} />
      </PieChart>
    </ResponsiveContainer>
    <div className="md-donut-total"><strong>{number.format(total)}</strong><span>applications</span></div></div>
    <ul className="md-legend" aria-label="Applications by current stage">
      {rows.map(row => <li key={row.name}>
        <i style={{ background: stageColor[row.name] }} aria-hidden="true" />
        <Link to={`/ats/applications?status=${encodeURIComponent(row.name)}`}>{row.name}</Link>
        <strong>{row.count}</strong><span>{Math.round(100 * row.count / total)}%</span>
      </li>)}
    </ul>
  </div>;
}

function Funnel({ conversion }) {
  if (!conversion.applications) return <Empty>No applications in this period.</Empty>;
  const steps = [
    ["Applications received", conversion.applications, null],
    ["Reached interview", conversion.interviewed, conversion.applicationToInterview],
    ["Confirmed hires", conversion.hired, conversion.interviewToHire],
  ];
  return <>
    <div className="md-rates">
      <div><span>Application → interview</span><strong>{percent(conversion.applicationToInterview)}</strong></div>
      <div><span>Interview → hire</span><strong>{percent(conversion.interviewToHire)}</strong></div>
    </div>
    <div className="md-funnel">{steps.map(([label, value, rate]) => <div key={label}>
      <span>{label}</span>
      <span className="md-funnel-track" aria-hidden="true"><i style={{ width: `${100 * value / conversion.applications}%` }} /></span>
      <strong>{value}</strong>{rate !== null && <small>{percent(rate)} of previous step</small>}
    </div>)}</div>
  </>;
}

function Bars({ rows, empty, valueKey = "count" }) {
  if (!rows.some(row => row[valueKey])) return <Empty>{empty}</Empty>;
  const max = Math.max(1, ...rows.map(row => row[valueKey]));
  return <div className="hr-bars">{rows.map(row => <div key={row.key ?? row.name}>
    <span>{row.name}</span><span className="crm-track" aria-hidden="true"><i style={{ width: `${100 * row[valueKey] / max}%` }} /></span>
    <strong>{row[valueKey]}</strong>
  </div>)}</div>;
}

function DepartmentChart({ rows }) {
  if (!rows.length) return <Empty>No jobs match these filters.</Empty>;
  return <>
    {rows.some(row => row.applications || row.hires) ? <div className="md-chart" aria-hidden="true">
      <ResponsiveContainer width="100%" height={Math.max(160, rows.length * 46 + 40)}>
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 18, bottom: 0, left: 0 }} barGap={2} barCategoryGap="28%">
          <CartesianGrid horizontal={false} stroke={grid} />
          <XAxis type="number" allowDecimals={false} tick={axis} tickLine={false} axisLine={{ stroke: grid }} />
          <YAxis type="category" dataKey="name" width={110} tick={axis} tickLine={false} axisLine={false} />
          <Tooltip cursor={{ fill: "#f1f5fb" }} />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="applications" name="Applications" fill={series[0]} radius={[0, 4, 4, 0]} isAnimationActive={false} />
          <Bar dataKey="hires" name="Confirmed hires" fill={series[1]} radius={[0, 4, 4, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer></div> : <Empty>No applications or hires in this period.</Empty>}
    <DataTable caption="Department-wise hiring" rows={rows} empty="No departments." columns={[
      ["Department", row => row.name], ["Active jobs", row => row.activeJobs, true], ["Openings", row => row.openings, true],
      ["Applications", row => row.applications, true], ["Interviews", row => row.interviews, true],
      ["Hires", row => row.hires, true], ["Hire rate", row => percent(row.hireRate), true],
    ]} />
  </>;
}

function Filters({ preset, setPreset, custom, setCustom, filters, setFilters, options, disabled }) {
  const set = key => value => setFilters(current => ({ ...current, [key]: value }));
  const active = preset !== "all" || Object.values(filters).some(Boolean);
  return <div className="crm-panel md-filters" role="group" aria-label="Dashboard filters">
    <Dropdown label="Date range" options={datePresets} value={preset} onChange={setPreset} />
    {preset === "custom" && <>
      <label>Start date<input type="date" value={custom[0]} max={custom[1] || undefined}
        onChange={event => setCustom([event.target.value, custom[1]])} /></label>
      <label>End date<input type="date" value={custom[1]} min={custom[0] || undefined}
        onChange={event => setCustom([custom[0], event.target.value])} /></label>
    </>}
    <Dropdown label="Department" disabled={disabled} value={filters.department} onChange={set("department")}
      options={[{ value: "", label: "All departments" }, ...(options?.departments ?? []).map(name => ({ value: name, label: name }))]} />
    <Dropdown label="Recruiter" disabled={disabled} searchable value={filters.recruiter} onChange={set("recruiter")}
      options={[{ value: "", label: "All recruiters" }, ...(options?.recruiters ?? []).map(row => ({ value: row.id, label: row.name }))]} />
    <Dropdown label="Job" disabled={disabled} searchable value={filters.job} onChange={set("job")}
      options={[{ value: "", label: "All jobs" }, ...(options?.jobs ?? []).map(row => ({ value: row.id, label: row.name }))]} />
    <Dropdown label="Application status" disabled={disabled} value={filters.stage} onChange={set("stage")}
      options={[{ value: "", label: "All statuses" }, ...(options?.stages ?? []).map(name => ({ value: name, label: name }))]} />
    <button type="button" className="crm-secondary md-clear" disabled={!active} onClick={() => {
      setPreset("all");
      setCustom(["", ""]);
      setFilters({ department: "", recruiter: "", job: "", stage: "" });
    }}><RotateCcw size={15} aria-hidden="true" /> Clear filters</button>
  </div>;
}

function CrmSummary() {
  const overview = useData("/api/reports/overview");
  const activities = useData("/api/reports/activities");
  const crm = overview.data;
  const followUps = activities.data;
  return <Panel title="CRM statistics" className="md-crm"
    description="Sales relationship records, reported separately from ATS recruitment. ATS filters above do not apply."
    action={<Link to="/crm">Open CRM <ArrowRight size={14} /></Link>}>
    <LoadStatus source={overview} label="CRM statistics" />
    {activities.error && <LoadStatus source={activities} label="CRM follow-ups" />}
    {crm && <div className="md-stat-grid">{[
      ["Leads", crm.totalLeads, `${percent(crm.leadConversionRate)} converted`, "/crm/leads"],
      ["Companies", crm.totalCompanies, null, "/crm/companies"],
      ["Contacts", crm.totalContacts, null, "/crm/contacts"],
      ["Deals", crm.totalDeals, `${crm.wonDeals} won · ${crm.lostDeals} lost`, "/crm/deals"],
      ["Pending follow-ups", followUps?.pendingActivities ?? "…", followUps ? `${followUps.overdueFollowUps} overdue` : null, "/crm/follow-ups"],
      ["CRM activities", crm.totalActivities, followUps ? `${followUps.completedActivities} completed` : null, "/crm/activities"],
    ].map(([label, value, note, to]) => <Link key={label} to={to}><span>{label}</span>
      <strong>{typeof value === "number" ? number.format(value) : value}</strong>{note && <small>{note}</small>}</Link>)}</div>}
  </Panel>;
}

function UsersPanel({ users }) {
  const max = Math.max(1, ...users.byRole.map(row => row.count));
  return <Panel title="Users and access" description="Registered accounts, excluding deleted accounts."
    action={<Link to="/ats/users">Manage users <ArrowRight size={14} /></Link>}>
    <div className="md-rates">
      <div><span>Active</span><strong>{users.active}</strong></div>
      <div><span>Inactive</span><strong>{users.inactive}</strong></div>
      <div><span>New in period</span><strong>{users.newInPeriod}</strong></div>
    </div>
    <h3 className="md-subhead">Role distribution</h3>
    <div className="hr-bars">{users.byRole.map(row => <div key={row.role}>
      <span>{roleNames[row.role] ?? row.role}</span>
      <span className="crm-track" aria-hidden="true"><i style={{ width: `${100 * row.count / max}%` }} /></span><strong>{row.count}</strong>
    </div>)}</div>
  </Panel>;
}

export default function ManagementDashboard() {
  const { user } = useAuth();
  const [preset, setPreset] = useState("all");
  const [custom, setCustom] = useState(["", ""]);
  const [filters, setFilters] = useState({ department: "", recruiter: "", job: "", stage: "" });
  const [start, end] = getRange(preset, custom, user.timezone);
  const valid = preset !== "custom" || (start && end && start <= end);
  const query = new URLSearchParams();
  if (start) query.set("start", start);
  if (end) query.set("end", end);
  if (filters.job) query.set("job_id", filters.job);
  if (filters.department) query.set("department", filters.department);
  if (filters.recruiter) query.set("recruiter_id", filters.recruiter);
  if (filters.stage) query.set("stage", filters.stage);
  const source = useData(valid ? `/api/ats/reports/dashboard?${query}` : null);
  const snapshot = source.data;
  const echoed = snapshot?.filters;
  // Only render a response that matches the current filters, so cards and charts never mix states.
  const report = valid && !source.loading && !source.error && echoed && (echoed.start ?? "") === start &&
    (echoed.end ?? "") === end && (echoed.job_id ?? "") === filters.job && (echoed.department ?? "") === filters.department &&
    (echoed.recruiter_id ?? "") === filters.recruiter && (echoed.stage ?? "") === filters.stage ? snapshot : null;
  const options = report?.options ?? snapshot?.options;
  const role = user.role;
  const isAdmin = admins.includes(role);
  const isManager = role === "HIRING_MANAGER";
  const [title, subtitle] = titles[role] ?? titles.HR_MANAGER;
  const dateFormat = user.atsPreferences?.dateFormat;
  const displayDate = value => formatAtsCalendarDate(value, dateFormat);
  const dateLabel = !start ? "All dates" : start === end ? displayDate(start) : `${displayDate(start)} to ${displayDate(end)}`;
  const appLink = status => `/ats/applications?${new URLSearchParams({ ...(status ? { status } : {}), ...(filters.job ? { job: filters.job } : {}) })}`;

  const s = report?.summary;
  const kpis = s && [
    [isManager ? "Assigned jobs" : "Total jobs", s.totalJobs, `${s.activeJobs} active · ${s.newJobs} opened in period`, BriefcaseBusiness, "violet", "/ats/jobs"],
    ["Open positions", s.openings, `${s.filledOpenings} filled on active jobs`, Columns3, "blue", "/ats/jobs?status=Active"],
    ["Applications", s.applications, "Received in period", ClipboardList, "blue", appLink()],
    ["Interviews scheduled", s.interviewsScheduled, "Upcoming in period", CalendarDays, "amber", "/ats/interviews"],
    ["Interviews completed", s.interviewsCompleted, `of ${s.interviewsTotal} in period`, CalendarCheck2, "green", "/ats/interviews"],
    ["Confirmed hires", s.hires, "Hired in period", UserCheck, "green", appLink("Hired")],
    ["Pending decisions", s.pendingDecisions, "Offers and interviewed candidates", Hourglass, "red", appLink("Offer")],
    ...(isAdmin && report.users ? [["Registered users", report.users.total, `${report.users.active} active · ${report.users.inactive} inactive`, UsersRound, "neutral", "/ats/users"]] : []),
    ...(!isManager ? [["Departments", s.departments, "With jobs in scope", Building2, "neutral", null]] : []),
  ];

  return <div className="hr-module md-dashboard">
    <header className="crm-heading"><div><h1>{title}</h1><p>{subtitle}</p></div>
      <div className="crm-actions">
        <Link className="crm-button crm-secondary" to="/ats/reports">Detailed reports</Link>
        <Link className="crm-button" to="/ats/jobs">View jobs</Link>
      </div>
    </header>
    <Filters preset={preset} setPreset={setPreset} custom={custom} setCustom={setCustom}
      filters={filters} setFilters={setFilters} options={options} disabled={!options} />
    {!valid && <p className="md-hint" role={start && end ? "alert" : "status"}>
      {start && end ? "Start date must be on or before end date." : "Choose a start and end date."}</p>}
    <LoadStatus source={source} label="dashboard" />
    {report && <>
      <p className="hr-report-scope">{dateLabel} · {echoed.timezone}
        {isManager && " · Assigned jobs only"}{role === "RECRUITER" && " · Recruiter performance shows your own jobs"}</p>
      <div className="md-kpis">{kpis.map(([label, value, note, icon, tone, to]) =>
        <Kpi key={label} label={label} value={value} note={note} icon={icon} tone={tone} to={to} />)}</div>

      <div className="md-grid md-grid-wide">
        <Panel title="Recruitment trends" description={`Applications received, interviews held and hires confirmed, by ${report.trendInterval}.`}>
          <TrendChart rows={report.trend} interval={report.trendInterval} displayDate={displayDate} />
        </Panel>
        <Panel title="Pipeline distribution" description="Current stage of applications received in the period."
          action={<Link to="/ats/pipeline">Open pipeline <ArrowRight size={14} /></Link>}>
          <PipelineDonut rows={report.pipeline} total={s.applications} />
        </Panel>
      </div>

      <div className="md-grid">
        <Panel title="Conversion" description="Of applications received in the period, how many reached interview and were hired.">
          <Funnel conversion={report.conversion} />
        </Panel>
        <Panel title={isManager ? "Interview completion status" : "Interview status"} description="Interviews starting in the period, by status.">
          <Bars rows={report.interviewStatus} empty="No interviews in this period." />
        </Panel>
        <Panel title="Pending recruitment activities" description="Open items right now. Not limited by the date range.">
          {report.pending.total ? <ul className="md-pending">{[
            ["Applications awaiting screening", report.pending.awaitingScreening, appLink("Applied")],
            ["In screening", report.pending.inScreening, appLink("Screening")],
            ["Interviewed, decision pending", report.pending.awaitingDecision, appLink("Interview")],
            ["Offers awaiting outcome", report.pending.offersPending, appLink("Offer")],
            ["Interview feedback outstanding", report.pending.feedbackPending, "/ats/interviews?status=Completed"],
          ].map(([label, count, to]) => <li key={label}><Link to={to}>{label}</Link><strong>{count}</strong></li>)}</ul>
            : <Empty>No pending recruitment activities.</Empty>}
        </Panel>
      </div>

      {isAdmin && report.users && <div className="md-grid md-grid-wide">
        <UsersPanel users={report.users} />
        <CrmSummary />
      </div>}

      <div className="md-grid md-grid-wide">
        <Panel title={isManager ? "Department-wise hiring progress" : "Department-wise hiring performance"}
          description="Grouped by the department recorded on each job.">
          <DepartmentChart rows={report.byDepartment} />
        </Panel>
        <Panel title={isManager ? "Pending hiring decisions" : "Upcoming interviews"}
          description={isManager ? "Offers and interviewed candidates that need an outcome." : "Next scheduled interviews in the period."}>
          {isManager ? <DataTable caption="Pending hiring decisions" rows={report.decisions} empty="No pending hiring decisions." columns={[
            ["Candidate", row => <Link to={`/ats/applications?application=${row.id}`}>{row.candidate}</Link>],
            ["Job", row => row.job], ["Stage", row => <span className="md-tag">{row.stage === "Offer" ? "Offer pending" : "Interviewed"}</span>],
          ]} /> : <UpcomingList rows={report.upcomingInterviews} user={user} />}
        </Panel>
      </div>

      {isManager && <Panel title="Interview schedule" description="Next scheduled interviews for your assigned jobs in the period.">
        <UpcomingList rows={report.upcomingInterviews} user={user} />
      </Panel>}

      <Panel title={role === "RECRUITER" ? "Your recruitment performance" : isManager ? "Recruiter performance for assigned jobs"
        : role === "HR_MANAGER" ? "Recruiter workload and performance" : "Recruiter-wise performance"}
        description="Jobs grouped by assigned recruiter. Applications, interviews and hires use the selected period.">
        <DataTable caption="Recruiter performance" rows={report.byRecruiter} empty="No recruiter data for these filters." columns={[
          ["Recruiter", row => row.name], ["Active jobs", row => row.activeJobs, true], ["Open positions", row => row.openings, true],
          ["Applications", row => row.applications, true], ["Interviews", row => row.interviews, true],
          ["Hires", row => row.hires, true], ["To interview", row => percent(row.interviewRate), true],
          ["Hire rate", row => percent(row.hireRate), true],
        ]} />
      </Panel>

      <Panel title={isManager ? "Job-wise recruitment progress" : "Job-wise application statistics"}
        description="Applications, interviews and hires in the period; positions filled is the current total."
        action={<Link to="/ats/jobs">All jobs <ArrowRight size={14} /></Link>}>
        <DataTable caption="Job-wise statistics" rows={report.byJob} empty="No jobs match these filters." columns={[
          ["Job", row => <Link to={`/ats/jobs?record=${row.id}`}>{row.name}</Link>], ["Department", row => row.department],
          ["Status", row => <span className="md-tag">{row.status}</span>], ["Applications", row => row.applications, true],
          ["Interviews", row => `${row.completedInterviews}/${row.interviews}`, true], ["Hires", row => row.hires, true],
          ["Positions filled", row => <span className="md-progress"><span className="crm-track" aria-hidden="true">
            <i style={{ width: `${Math.min(100, 100 * row.filled / row.openings)}%` }} /></span>{row.filled}/{row.openings}</span>],
        ]} />
      </Panel>

      <div className="md-grid md-grid-wide">
        <Panel title="Recent recruitment activity" description="Latest application stage changes in the period.">
          {report.recentActivity.length ? <ul className="md-feed">{report.recentActivity.map(row => <li key={row.id}>
            <span className="crm-icon crm-tone-blue"><ClipboardList size={16} aria-hidden="true" /></span>
            <div><Link to={`/ats/applications?application=${row.applicationId}`}>{row.candidate}</Link> moved to <b>{row.stage}</b>
              <small>{row.job} · by {row.actor} · {formatAtsDate(row.at, user)}</small></div>
          </li>)}</ul> : <EmptyState title="No recruitment activity in this period" compact />}
        </Panel>
        {isAdmin && report.users ? <Panel title="Recent system activity" description="Most recently created user accounts.">
          {report.users.recent.length ? <ul className="md-feed">{report.users.recent.map(row => <li key={row.id}>
            <span className="crm-icon crm-tone-neutral"><Users size={16} aria-hidden="true" /></span>
            <div><b>{row.name}</b> account created as {roleNames[row.role] ?? row.role}
              <small>{row.active ? "Active" : "Inactive"} · {formatAtsDate(row.at, user)}</small></div>
          </li>)}</ul> : <EmptyState title="No user accounts" compact />}
        </Panel> : <div className="ats-quick-links md-links">
          <Link className="crm-panel" to="/ats/candidates"><Users size={18} /> Candidate directory</Link>
          <Link className="crm-panel" to="/ats/interviews"><CalendarDays size={18} /> Interview schedule</Link>
          <Link className="crm-panel" to="/ats/notifications"><Bell size={18} /> Notifications</Link>
          {isAdmin && <Link className="crm-panel" to="/ats/cin-verification"><ShieldCheck size={18} /> CIN Verification</Link>}
        </div>}
      </div>
      <p className="hr-report-footnote">Dates use your time zone ({echoed.timezone}). Applications use the date received, interviews
        their start time and hires the date the application was last moved to Hired. Job, position and pending counts reflect the current state.</p>
    </>}
  </div>;
}

function UpcomingList({ rows, user }) {
  if (!rows.length) return <EmptyState title="No upcoming interviews in this period" compact />;
  return <ul className="md-feed">{rows.map(row => <li key={row.id}>
    <span className="crm-icon crm-tone-amber"><CalendarDays size={16} aria-hidden="true" /></span>
    <div><Link to={`/ats/interviews?record=${row.id}`}>{row.candidate}</Link> · {row.job}
      <small>{formatAtsDate(row.startsAt, user)} · {row.interviewer || "Interviewer unavailable"} · {row.status}</small></div>
  </li>)}</ul>;
}
