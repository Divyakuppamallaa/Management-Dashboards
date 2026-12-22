import { useState } from "react";
import { Link } from "react-router-dom";
import { BriefcaseBusiness, CalendarDays, ClipboardList, Columns3, Download, Printer, Users } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useData } from "../hooks";
import { useAuth } from "../session";
import { Dropdown, LoadStatus } from "./HrControls";
import { formatAtsCalendarDate } from "./hrState";
import { datePresets as presets, getRange } from "./dateRange";

const metrics = [
  ["activeJobs", "Active jobs", BriefcaseBusiness, "/ats/jobs?status=Active"],
  ["openings", "Openings on active jobs", Columns3, "/ats/jobs?status=Active"],
  ["applications", "Applications", ClipboardList, "/ats/applications"],
  ["hired", "Confirmed hires", Users, "/ats/applications?status=Hired"],
  ["scheduled", "Upcoming interviews", CalendarDays, "/ats/interviews"],
];

function Bars({ rows, empty }) {
  if (!rows.some(row => row.count)) return <p className="hr-chart-empty">{empty}</p>;
  const max = Math.max(1, ...rows.map(row => row.count));
  return <div className="hr-bars">{rows.map(row => <div key={row.id ?? row.name}>
    <span>{row.name}</span><span className="crm-track" aria-hidden="true"><i style={{ width: `${100 * row.count / max}%` }} /></span>
    <strong>{row.count}</strong>
  </div>)}</div>;
}

function ReportPanel({ title, description, children }) {
  return <section className="crm-panel hr-report-panel">
    <h2>{title}</h2><p>{description}</p>{children}
  </section>;
}

function exportCsv(report, period, job, timezone) {
  const rows = [["Section", "Measure", "Value"], ["Filter", "Date range", period],
    ["Filter", "Job", job], ["Filter", "Job ID", report.filters.job_id ?? "All jobs"],
    ["Filter", "Start date", report.filters.start ?? ""], ["Filter", "End date", report.filters.end ?? ""], ["Filter", "Time zone", timezone],
    ...metrics.map(([key, label]) => ["Summary", label, report[key]]),
    ...[["Applications by stage", report.stages], ["Hiring trends", report.trend], ["Job-wise applications", report.byJob],
      ["Recruitment sources", report.sources]].flatMap(([section, values]) => values.map(row => [section, row.name, row.count])),
    ["Conversion", "Applications with completed interviews", report.conversion.interviewed],
    ["Conversion", "Of those, currently hired", report.conversion.hired],
    ["Conversion", "Other current stages", report.conversion.interviewed - report.conversion.hired],
  ];
  const csv = rows.map(row => row.map(value => {
    const raw = String(value);
    const safe = /^[\s]*[=+@-]|^[\t\r\n]/.test(raw) ? "'" + raw : raw;
    return '"' + safe.replaceAll('"', '""') + '"';
  }).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "hireflow-recruitment-report.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function HrReports() {
  const { user } = useAuth();
  const [preset, setPreset] = useState("all");
  const [custom, setCustom] = useState(["", ""]);
  const [job, setJob] = useState("");
  const [start, end] = getRange(preset, custom, user.timezone);
  const valid = preset !== "custom" || (start && end && start <= end);
  const query = new URLSearchParams();
  if (start) query.set("start", start);
  if (end) query.set("end", end);
  if (job) query.set("job_id", job);
  const source = useData(valid ? `/api/ats/reports/analytics?${query}` : null);
  const jobs = useData("/api/ats/options");
  const snapshot = source.data;
  const filters = snapshot?.filters;
  const report = valid && !source.loading && !source.error && filters &&
    (filters.job_id ?? "") === job && (filters.start ?? "") === start &&
    (filters.end ?? "") === end && filters.timezone === user.timezone ? snapshot : null;
  const jobOptions = [{ value: "", label: "All jobs" }, ...(report?.jobs ?? jobs.data?.jobs ?? []).map(row => ({ value: row.id, label: row.name }))];
  const jobName = jobOptions.find(option => option.value === job)?.label ?? "Selected job";
  const dateFormat = user.atsPreferences?.dateFormat;
  const displayDate = value => formatAtsCalendarDate(value, dateFormat);
  const dateLabel = !start ? "All dates" : start === end ? displayDate(start) : `${displayDate(start)} to ${displayDate(end)}`;
  const trend = report?.trend.map(row => ({ ...row, name: displayDate(row.name) }));

  return <div className="hr-module hr-report">
    <header className="crm-heading"><div><h1>Recruitment Reports</h1><p>Review hiring activity across the jobs you can access.</p></div>
      <div className="crm-actions hr-export">
        <button className="crm-secondary" disabled={!report || source.loading || !!source.error}
          onClick={() => exportCsv(report, dateLabel, jobName, user.timezone)}><Download size={16} /> Download CSV</button>
        <button className="crm-secondary" disabled={!report || source.loading || !!source.error}
          onClick={() => window.print()}><Printer size={16} /> Save as PDF</button>
      </div>
    </header>
    <div className="crm-panel hr-report-filters">
      <Dropdown label="Date range" options={presets} value={preset} onChange={setPreset} />
      <Dropdown label="Job" options={jobOptions} value={job} onChange={setJob} searchable disabled={jobs.loading || !!jobs.error} />
      {preset === "custom" && <>
        <label>Start date<input type="date" value={custom[0]} max={custom[1] || undefined}
          onChange={event => setCustom([event.target.value, custom[1]])} /></label>
        <label>End date<input type="date" value={custom[1]} min={custom[0] || undefined}
          onChange={event => setCustom([custom[0], event.target.value])} /></label>
      </>}
    </div>
    {jobs.error && <LoadStatus source={jobs} label="job filters" />}
    {!valid && <p role={start && end ? "alert" : "status"}>{start && end ? "Start date must be on or before end date." : "Choose a start and end date."}</p>}
    <LoadStatus source={source} label="recruitment analytics" />
    {report && <>
      <p className="hr-report-scope">{dateLabel} · {jobName} · {user.timezone}</p>
      <div className="hr-report-metrics">{metrics.map(([key, label, Icon, path]) => {
        const target = job && path.startsWith("/ats/applications") ? `${path}${path.includes("?") ? "&" : "?"}job=${job}` : path;
        return <Link className="crm-panel crm-metric" to={target} key={key}>
          <span className="crm-icon crm-tone-violet"><Icon size={19} aria-hidden="true" /></span><span>{label}</span><strong>{report[key]}</strong>
        </Link>;
      })}</div>
      <div className="hr-report-grid">
        <ReportPanel title="Applications by stage" description="Current stages of applications received in the selected period.">
          <Bars rows={report.stages} empty="No applications in this period." />
        </ReportPanel>
        <ReportPanel title="Hiring trends" description="Most recent hire dates for applications currently marked hired.">
          {report.trend.length ? <>
            <div className="hr-line-chart" aria-hidden="true"><ResponsiveContainer width="100%" height={190}>
              <LineChart data={trend} margin={{ top: 12, right: 18, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke="#E2E8F0" /><XAxis dataKey="name" /><YAxis width={32} allowDecimals={false} />
                <Tooltip /><Line type="linear" dataKey="count" name="Confirmed hires" stroke="#2563EB" strokeWidth={2} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer></div>
            <details><summary>Hiring trend data</summary><Bars rows={trend} /></details>
            <div className="hr-print-trend"><Bars rows={trend} /></div>
          </> : <p className="hr-chart-empty">No confirmed hires in this period.</p>}
        </ReportPanel>
        <ReportPanel title="Job-wise applications" description="Applications received by job posting.">
          <Bars rows={report.byJob} empty="No applications by job in this period." />
        </ReportPanel>
        <ReportPanel title="Recruitment source performance" description="Applications grouped by recorded source.">
          <Bars rows={report.sources} empty="No recruitment source data in this period." />
        </ReportPanel>
        <ReportPanel title="Interview-to-hire conversion" description="Each application counts once if it had a completed interview in the selected period.">
          {report.conversion.interviewed ? <>
            <p className="hr-conversion"><strong>{new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 })
              .format(report.conversion.hired / report.conversion.interviewed)}</strong>
              {report.conversion.hired} of {report.conversion.interviewed} interviewed applications are currently hired.</p>
            <Bars rows={[{ name: "Currently hired", count: report.conversion.hired },
              { name: "Other current stages", count: report.conversion.interviewed - report.conversion.hired }]} />
          </> : <p className="hr-chart-empty">No completed interviews in this period.</p>}
        </ReportPanel>
      </div>
      <p className="hr-report-footnote">The date range uses job creation dates for active jobs and openings, and interview start dates for upcoming interviews.</p>
    </>}
  </div>;
}
