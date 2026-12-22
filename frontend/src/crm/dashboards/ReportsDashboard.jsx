import { useState } from "react";
import { Download } from "lucide-react";
import { RefreshRecords } from "../ui";
import { useCrm } from "../crmContext";
import { money, progress } from "../format";

function exportCsv(rows) {
  const cell = value => {
    const text = String(value ?? "");
    return '"' + (/^[\s]*[=+@-]/.test(text) ? "'" : "") + text.replaceAll('"', '""') + '"';
  };
  const url = URL.createObjectURL(new Blob(["\ufeff", rows.map(row => row.map(cell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "hireflow-crm-report.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export default function ReportsDashboard() {
  const { records } = useCrm();
  const [month, setMonth] = useState("");
  const included = value => !month || value?.slice(0, 7) === month;
  const leads = records.leads.filter(row => included(row.createdAt));
  const deals = records.deals.filter(row => ["Won", "Lost"].includes(row.stage) && included(row.actualCloseDate || row.closeDate));
  const won = deals.filter(row => row.stage === "Won");
  const booked = rows => rows.reduce((sum, row) => sum + Number(row.agreedAmount ?? row.amount ?? 0), 0);
  const owners = [...new Set([...leads, ...deals].map(row => row.owner || "Unassigned"))];
  const summary = owners.map(owner => {
    const owned = leads.filter(row => (row.owner || "Unassigned") === owner);
    const closed = deals.filter(row => (row.owner || "Unassigned") === owner);
    const won = closed.filter(row => row.stage === "Won");
    return [owner, owned.length, owned.filter(row => row.stage === "Converted").length, won.length, closed.length - won.length, booked(won)];
  });
  const columns = ["BDE", "Leads", "Converted", "Won", "Lost", "Booked revenue (INR)"];
  return <><header className="crm-heading"><div><h1>CRM Reports</h1><p>Track lead conversion, booked revenue and client hiring.</p></div>
    <div className="crm-actions"><RefreshRecords /><button onClick={() => exportCsv([columns, ...summary])}><Download size={16} /> Export BDE report</button></div></header>
    <div className="crm-toolbar"><label>Reporting month <input type="month" value={month} onChange={e => setMonth(e.target.value)} /></label><button className="crm-secondary" onClick={() => setMonth("")}>All dates</button></div>
    <div className="crm-metrics">{[["Lead conversion", `${leads.length ? Math.round(leads.filter(row => row.stage === "Converted").length / leads.length * 100) : 0}%`], ["Deals won", won.length], ["Booked revenue", money(booked(won))]].map(([label, value]) => <article className="crm-panel crm-metric" key={label}><span>{label}</span><strong>{value}</strong></article>)}</div>
    <section className="crm-panel crm-editor"><h2>BDE performance</h2><div className="crm-table-wrap"><table><thead><tr>{columns.map(label => <th key={label}>{label}</th>)}</tr></thead>
      <tbody>{summary.map(row => <tr key={row[0]}>{row.map((item, index) => <td key={index}>{index === 5 ? money(item) : item}</td>)}</tr>)}
        {!summary.length && <tr><td colSpan={6}>No activity in this period.</td></tr>}</tbody></table></div></section>
    <section className="crm-panel"><h2>Client hiring snapshot</h2><div className="crm-table-wrap"><table><thead><tr><th>Company</th><th>Linked jobs</th><th>Total openings</th><th>Confirmed hires</th></tr></thead>
      <tbody>{records.companies.map(company => {
        const jobs = records.jobs.filter(job => job.companyId === company.id);
        return <tr key={company.id}><td>{company.name}</td><td>{jobs.length}</td><td>{jobs.reduce((n, row) => n + Number(row.openings), 0)}</td><td>{jobs.reduce((n, row) => n + progress(row).hired, 0)}</td></tr>;
      })}</tbody></table></div></section>
  </>;
}
