import { useState } from "react";
import { Link } from "react-router-dom";
import { Building2, CheckCircle2, ClipboardCheck, Clock, ExternalLink, Search, ShieldAlert } from "lucide-react";
import { api } from "../../api";
import { Feedback } from "../../Auth";
import { useAction, useData } from "../../hooks";
import { admins, useAuth } from "../../session";
import { EmptyState } from "../../components/shared/EmptyState";
import { ErrorState } from "../../components/shared/ErrorState";
import { LoadingState } from "../../components/shared/LoadingState";
import "./cinVerification.css";

const BASE = "/api/crm/cin-verifications";
const MCA = "https://www.mca.gov.in/";
const statuses = ["Not provided", "Pending review", "Manually matched", "Name mismatch", "Review required", "Not found", "Unable to verify"];
const registryStatuses = ["Active", "Strike Off", "Under Liquidation", "Amalgamated", "Dormant", "Other"];
const tones = {
  "Not provided": "neutral", "Pending review": "warning", "Manually matched": "match",
  "Name mismatch": "danger", "Review required": "warning", "Not found": "danger", "Unable to verify": "neutral",
};
const formatTime = value => value ? new Date(value).toLocaleString() : "—";

function CinStatus({ status }) {
  return <span className={`crm-status cin-status-${tones[status] || "neutral"}`}>{status}</span>;
}

function CinEditor({ row, action, onClose, onChange, loading }) {
  const [cin, setCin] = useState(row.cin || "");
  const [lookup, setLookup] = useState("Found");
  const [registryName, setRegistryName] = useState("");
  const [registryStatus, setRegistryStatus] = useState("");
  const [notes, setNotes] = useState("");
  const [attested, setAttested] = useState(false);
  const [demo, setDemo] = useState(null);
  const busy = action.busy || loading;
  const unchanged = cin.trim().toUpperCase() === (row.cin || "");
  const url = `${BASE}/${row.companyId}`;

  function save(value) {
    action.run(async () => {
      const updated = await api(`${url}/cin`, { method: "PUT", body: { cin: value, expectedVersion: row.version } });
      onChange(updated);
    }, value ? "CIN saved. A registry review is still required." : "CIN cleared.");
  }

  function verifyDemo() {
    setDemo(null);
    action.run(async () => {
      const response = await api(`${url}/demo-verify`, { method: "POST", body: {
        cin: row.cin, expectedVersion: row.version, expectedCompanyName: row.companyName,
      } });
      setDemo(response.demo);
      onChange(response.detail);
    }, "Demo lookup completed. No real registry verification performed.");
  }

  function record(event) {
    event.preventDefault();
    action.run(async () => {
      const updated = await api(`${url}/review`, { method: "POST", body: {
        cin: row.cin, expectedVersion: row.version, expectedCompanyName: row.companyName, lookup,
        registryName: lookup === "Found" ? registryName.trim() : null,
        registryStatus: lookup === "Found" ? registryStatus.trim() : null,
        notes: notes.trim(), attested,
      } });
      onChange(updated);
    }, "Manual MCA review recorded.");
  }

  return <section className="crm-panel crm-editor cin-editor" aria-label="Company CIN details">
    <div className="crm-panel-head">
      <div><h2>{row.companyName}</h2><p>Company status: {row.companyStatus}</p></div>
      <div className="crm-actions"><CinStatus status={row.status} /><button className="crm-secondary" onClick={onClose} disabled={action.busy}>Close</button></div>
    </div>
    {row.needsRecheck && <p className="cin-warning" role="alert">The CRM company name changed after the previous lookup. Review the current name again.</p>}
    <form className="crm-form" onSubmit={event => { event.preventDefault(); save(cin.trim().toUpperCase()); }}>
      <label className="cin-input-label">Corporate Identification Number (CIN)
        <input name="cin" value={cin} onChange={event => setCin(event.target.value.toUpperCase())}
          placeholder="Enter company CIN" maxLength={21} minLength={21}
          pattern="[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}" autoComplete="off"
          required disabled={busy} />
        <small>Saving checks the format, not the company's registration.</small>
      </label>
      <div className="crm-actions">
        <button disabled={busy || unchanged}>Save CIN</button>
        {row.cin && <button type="button" className="crm-secondary" disabled={busy} onClick={() => {
          if (window.confirm("Clear this company's CIN? Its past reviews remain in history.")) save(null);
        }}>Clear CIN</button>}
      </div>
    </form>
    {!row.cin && <p className="cin-muted">A missing CIN is not a fraud finding. Some business types do not use a CIN.</p>}
    {row.cin && <>
      <div className="cin-divider" />
      <h3>Automatic verification — development mode</h3>
      <p className="cin-warning">Synthetic test data only. Does not contact MCA or change the real verification status.</p>
      <div className="crm-actions"><button type="button" disabled={busy || !unchanged} onClick={verifyDemo}>Verify Company (Demo)</button></div>
      {demo && unchanged && <dl className="crm-details" aria-live="polite">
        <div><dt>Demo result</dt><dd>DEMO: {demo.result}</dd></div>
        <div><dt>Simulated name</dt><dd>{demo.registryName || "—"}</dd></div>
        <div><dt>Simulated registration status</dt><dd>{demo.registryStatus || "—"}</dd></div>
        <div><dt>Simulated registration date</dt><dd>{demo.registrationDate || "—"}</dd></div>
      </dl>}
      <div className="cin-divider" />
      <div className="crm-panel-head">
        <div><h3>Record a manual registry check</h3><p>Open MCA Services → View Company / LLP Master Data. Search the saved CIN and compare the legal name and registration status.</p></div>
        <a className="crm-button crm-secondary" href={MCA} target="_blank" rel="noopener noreferrer"><ExternalLink size={16} /> Open MCA portal</a>
      </div>
      {row.review && <dl className="crm-details">
        <div><dt>Last checked</dt><dd>{formatTime(row.review.reviewedAt)}</dd></div>
        <div><dt>Reviewer</dt><dd>{row.review.reviewerName}</dd></div>
        <div><dt>Registry name</dt><dd>{row.review.registryName || "—"}</dd></div>
        <div><dt>Registry status</dt><dd>{row.review.registryStatus || "—"}</dd></div>
      </dl>}
      {!unchanged && <p className="cin-warning">Save or revert the edited CIN before recording a registry review.</p>}
      <form className="crm-form" onSubmit={record}>
        <label>Lookup result
          <select value={lookup} onChange={event => { setLookup(event.target.value); setAttested(false); }} disabled={busy}>
            <option>Found</option><option>Not found</option><option>Unavailable</option>
          </select>
        </label>
        {lookup === "Found" && <>
          <label>Registered company name<input value={registryName} onChange={event => { setRegistryName(event.target.value); setAttested(false); }} maxLength={200} required disabled={busy} /></label>
          <label>Registration status on MCA
            <select value={registryStatus} onChange={event => { setRegistryStatus(event.target.value); setAttested(false); }} required disabled={busy}>
              <option value="">Select registration status</option>
              {registryStatuses.map(value => <option key={value} value={value}>{value}</option>)}
            </select>
            <small>If the exact status is not listed, select Other and record the exact MCA wording in the notes.</small>
          </label>
        </>}
        <label className="crm-wide">Review notes / reference
          <textarea rows={3} maxLength={2000} value={notes} onChange={event => { setNotes(event.target.value); setAttested(false); }} required disabled={busy} placeholder="Record what you observed; do not include personal documents or credentials." />
        </label>
        <label className="crm-wide cin-check"><input type="checkbox" checked={attested} onChange={event => setAttested(event.target.checked)} disabled={busy} required />
          I performed this lookup on MCA and recorded the result accurately.
        </label>
        <div className="crm-actions"><button disabled={busy || !attested || !unchanged}>Record review</button></div>
      </form>
    </>}
    <div className="cin-divider" />
    <h3>Verification history</h3>
    {row.history.length === 0 ? <EmptyState compact title="No CIN activity yet" /> :
      <div className="crm-table-wrap cin-history" role="region" aria-label="CIN verification history" tabIndex={0}>
        <table><thead><tr><th>Recorded at</th><th>Event</th><th>CIN</th><th>Reviewer</th><th>Result / notes</th></tr></thead>
          <tbody>{row.history.map(event => <tr key={event.id}>
            <td>{formatTime(event.createdAt)}</td><td>{event.event}<small>{event.companyName}</small></td>
            <td className="cin-number">{event.cin || "—"}</td><td>{event.reviewerName}</td>
            <td><CinStatus status={event.status} />
              {event.details.registryName && <small>{event.details.registryName} · {event.details.registryStatus}</small>}
              {event.details.notes && <small className="cin-note">{event.details.notes}</small>}
              {event.details.previousCin && <small>Previous CIN: {event.details.previousCin}</small>}
            </td>
          </tr>)}</tbody>
        </table>
      </div>}
  </section>;
}

function VerificationWorkspace() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState(null);
  const [updatedDetail, setUpdatedDetail] = useState(null);
  const action = useAction();
  const params = new URLSearchParams({ q: search, page, limit: 20 });
  if (status) params.set("status", status);
  const source = useData(`${BASE}?${params}`);
  const detail = useData(selected ? `${BASE}/${selected}` : null);
  const data = source.data;
  const count = data?.summary || {};
  const attention = ["Name mismatch", "Review required", "Not found", "Unable to verify"].reduce((n, key) => n + (count[key] || 0), 0);
  const pages = Math.max(1, Math.ceil((data?.total || 0) / (data?.pageSize || 20)));
  const refresh = () => { setUpdatedDetail(null); source.reload(); detail.reload(); };
  const handleUpdate = updated => { setUpdatedDetail(updated); source.reload(); detail.reload(); };
  const currentDetail = updatedDetail?.companyId === selected && detail.loading ? updatedDetail : detail.data;

  return <div className="cin-verification">
    <header className="crm-heading">
      <div><h1>CIN Verification</h1><p>Review corporate registration against MCA records. Manual checks are not automated registry verification.</p></div>
      <button type="button" className="crm-secondary" disabled={source.loading || action.busy} onClick={refresh}>Refresh</button>
    </header>
    {data && <div className="crm-metrics">
      {[
        ["Companies", data.totalCompanies, Building2, "blue"],
        ["CIN not provided", count["Not provided"], ClipboardCheck, "violet"],
        ["Pending review", count["Pending review"], Clock, "amber"],
        ["Manually matched", count["Manually matched"], CheckCircle2, "green"],
        ["Needs attention", attention, ShieldAlert, "amber"],
      ].map(([label, value, Icon, tone]) => <article key={label} className="crm-panel crm-metric">
        <span className={`crm-icon crm-tone-${tone}`}><Icon size={19} /></span><span>{label}</span><strong>{value ?? 0}</strong>
      </article>)}
    </div>}
    <Feedback notice={action.notice} />
    {selected && (detail.loading && !currentDetail ? <LoadingState message="Loading company CIN details..." compact /> :
      detail.error ? <ErrorState title="Unable to load company" message={detail.error.message} onRetry={detail.reload} compact /> :
      currentDetail && <CinEditor key={`${currentDetail.companyId}:${currentDetail.version}:${currentDetail.companyName}`}
        row={currentDetail} action={action} loading={detail.loading} onChange={handleUpdate} onClose={() => { setSelected(null); setUpdatedDetail(null); action.clear(); }} />)}
    <section className="crm-panel">
      <div className="crm-panel-head"><div><h2>Company records</h2><p>Choose a company to save its CIN or record a review.</p></div>
        <Link to="/crm/companies">Manage companies</Link></div>
      <div className="crm-toolbar">
        <label className="crm-search"><Search size={16} /><input aria-label="Search companies or CIN" placeholder="Search company or CIN" value={search}
          onChange={event => { setSearch(event.target.value); setPage(1); }} /></label>
        <select aria-label="Verification status" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
          <option value="">All verification statuses</option>
          {statuses.map(value => <option key={value}>{value}</option>)}
        </select>
        {data && <span>{data.total} {data.total === 1 ? "company" : "companies"}</span>}
      </div>
      {source.error ? <ErrorState message={source.error.message} onRetry={source.reload} compact /> :
        source.loading ? <LoadingState message="Loading CIN records..." compact /> :
        !data?.items.length ? <EmptyState compact title={data?.totalCompanies ? "No companies match these filters" : "No companies yet"} /> :
        <div className="crm-table-wrap" role="region" aria-label="Company CIN records" tabIndex={0}>
          <table><thead><tr><th>Company</th><th>CIN</th><th>Verification status</th><th>Last review</th><th>Action</th></tr></thead>
            <tbody>{data.items.map(row => <tr key={row.companyId}>
              <td><strong>{row.companyName}</strong><small>{row.companyStatus}</small></td>
              <td className="cin-number">{row.cin || "—"}</td><td><CinStatus status={row.status} /></td>
              <td>{formatTime(row.review?.reviewedAt)}</td>
              <td><button type="button" className="crm-secondary" disabled={action.busy} onClick={() => { setUpdatedDetail(null); setSelected(row.companyId); action.clear(); }}>
                {row.cin ? "Review" : "Add CIN"}
              </button></td>
            </tr>)}</tbody>
          </table>
        </div>}
      {data && <div className="crm-toolbar cin-pagination">
        <button className="crm-secondary" disabled={page <= 1 || source.loading} onClick={() => setPage(value => value - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className="crm-secondary" disabled={page >= pages || source.loading} onClick={() => setPage(value => value + 1)}>Next</button>
      </div>}
    </section>
  </div>;
}

export default function CinVerificationDashboard() {
  const { user } = useAuth();
  if (!admins.includes(user.role)) return <ErrorState title="Access denied" message="Only administrators can manage CIN verification." />;
  return <VerificationWorkspace />;
}
