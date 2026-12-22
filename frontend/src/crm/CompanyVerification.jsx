import { useId, useState } from "react";
import { api } from "../api";
import { Feedback } from "../Auth";
import { useAction, useData } from "../hooks";
import { StatusBadge } from "../components/shared/StatusBadge";
import { CompanyRegistration } from "./CompanyRegistration";
import "./companyVerification.css";

const tone = { Pending: "amber", Verified: "green", Failed: "red", Rejected: "red" };

function VerificationStatus({ status }) {
  return <StatusBadge value={status} tone={tone[status]} />;
}

function dateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString();
}

function ReviewForm({ event, disabled, onReview }) {
  const [decision, setDecision] = useState("");
  const evidenceRequired = decision === "Verified" || decision === "Rejected";
  function submit(eventSubmit) {
    eventSubmit.preventDefault();
    const fields = new FormData(eventSubmit.currentTarget);
    const optional = name => String(fields.get(name) || "").trim() || null;
    onReview({
      requestId: event.id,
      decision,
      source: String(fields.get("source") || "").trim(),
      reference: optional("reference"),
      registryName: optional("registryName"),
      notes: String(fields.get("notes") || "").trim(),
      attested: fields.get("attested") === "on",
    });
  }
  return <form className="crm-form company-verification-review" onSubmit={submit}>
    <label>Review decision
      <select value={decision} onChange={eventChange => setDecision(eventChange.target.value)} required disabled={disabled}>
        <option value="">Choose a decision</option>
        <option value="Verified">Approve as manually verified</option>
        <option value="Failed">Unable to verify</option>
        <option value="Rejected">Reject registration</option>
      </select>
    </label>
    <label>Registry or evidence source
      <input name="source" placeholder="Official registry or authorized provider" maxLength={200} required disabled={disabled} />
    </label>
    <label>Evidence reference {evidenceRequired ? "(required)" : "(optional)"}
      <input name="reference" placeholder="Lookup reference or internal evidence ID" maxLength={500} required={evidenceRequired} disabled={disabled} />
    </label>
    <label>Registered name from source
      <input name="registryName" maxLength={200} required={decision === "Verified"} disabled={disabled} />
    </label>
    <label className="crm-wide">Review notes
      <textarea name="notes" rows={3} maxLength={2000} required disabled={disabled} />
    </label>
    <label className="crm-wide company-verification-attestation">
      <input type="checkbox" name="attested" required disabled={disabled} />
      <span>I have reviewed the authorized source or documented why verification failed, and confirm that this manual decision is accurate.</span>
    </label>
    <div className="crm-actions">
      <button type="submit" disabled={disabled || !decision}>Save review decision</button>
    </div>
  </form>;
}

function IdentifierCard({ item, registrationVersion, disabled, onRequest, onReview }) {
  const current = item.latest;
  const awaitingReview = current?.status === "Pending";
  return <section className="company-verification-card">
    <header className="crm-panel-head">
      <div>
        <h3>{item.identifierType}</h3>
        <p className="company-verification-identifier">{item.identifier || "Not provided"}</p>
      </div>
      {item.identifier && <VerificationStatus status={item.status} />}
    </header>
    {item.identifier ? <>
      {current ? <dl className="crm-details">
        <div><dt>Method</dt><dd>Manual review</dd></div>
        <div><dt>{awaitingReview ? "Requested" : "Reviewed"}</dt><dd>{dateTime(current.createdAt)}</dd></div>
        <div><dt>Admin</dt><dd>{current.actorName}</dd></div>
        {current.source && <div><dt>Source</dt><dd>{current.source}</dd></div>}
        {current.reference && <div><dt>Evidence reference</dt><dd>{current.reference}</dd></div>}
        {current.registryName && <div><dt>Registry name</dt><dd>{current.registryName}</dd></div>}
      </dl> : <p className="company-verification-note">Verification has not been requested for the current registration.</p>}
      {current?.notes && <p className="company-verification-notes">{current.notes}</p>}
      {awaitingReview
        ? <ReviewForm key={current.id} event={current} disabled={disabled} onReview={onReview} />
        : <div className="crm-actions">
          <button type="button" disabled={disabled || !registrationVersion}
            onClick={() => onRequest(item.identifierType)}>
            {current ? "Verify again" : "Verify"}
          </button>
        </div>}
    </> : <p className="company-verification-note">Save a {item.identifierType} in the company registration form to enable verification.</p>}
  </section>;
}

function CinIdentifierCard({ item, record, disabled, onReview }) {
  const [open, setOpen] = useState(false);
  const [lookup, setLookup] = useState("");
  const aligned = Boolean(item.identifier && record.cin === item.identifier);
  const found = lookup === "Found";
  const review = aligned ? record.review : null;

  function submit(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);

    onReview({
      cin: record.cin,
      expectedVersion: record.version,
      expectedCompanyName: record.companyName,
      lookup,
      registryName: found ? String(fields.get("registryName") || "").trim() : null,
      registryStatus: found ? String(fields.get("registryStatus") || "") : null,
      notes: String(fields.get("notes") || "").trim(),
      attested: fields.get("attested") === "on",
    });
  }

  return <section className="company-verification-card">
    <header className="crm-panel-head">
      <div>
        <h3>CIN</h3>
        <p className="company-verification-identifier">
          {item.identifier || "Not provided"}
        </p>
      </div>
      {item.identifier && <VerificationStatus status={item.status} />}
    </header>

    {aligned ? <>
      <dl className="crm-details">
        <div><dt>CIN review status</dt><dd>{record.status}</dd></div>
        <div><dt>Method</dt><dd>Manual MCA review</dd></div>
        {review && <>
          <div><dt>Admin</dt><dd>{review.reviewerName}</dd></div>
          <div><dt>Reviewed</dt><dd>{dateTime(review.reviewedAt)}</dd></div>
          <div><dt>Registry name</dt><dd>{review.registryName || "Not available"}</dd></div>
          <div><dt>Registry status</dt><dd>{review.registryStatus || "Not available"}</dd></div>
        </>}
      </dl>

      {record.needsRecheck && <p className="company-verification-note">
        Company name changed. Record a new CIN review.
      </p>}

      {review?.notes && <p className="company-verification-notes">{review.notes}</p>}

      <button type="button" disabled={disabled || !record.version}
        onClick={() => setOpen(value => !value)}>
        {open ? "Cancel review" : review ? "Review CIN again" : "Review CIN"}
      </button>

      {open && <form className="crm-form company-verification-review" onSubmit={submit}>
        <label>Registry lookup
          <select value={lookup} onChange={event => setLookup(event.target.value)}
            disabled={disabled} required>
            <option value="">Choose a result</option>
            <option value="Found">Found</option>
            <option value="Not found">Not found</option>
            <option value="Unavailable">Unavailable</option>
          </select>
        </label>

        {found && <>
          <label>Company name from registry
            <input name="registryName" maxLength={200} required disabled={disabled} />
          </label>
          <label>Registry status
            <select name="registryStatus" required disabled={disabled}>
              <option value="">Choose a status</option>
              {["Active", "Strike Off", "Under Liquidation",
                "Amalgamated", "Dormant", "Other"].map(value =>
                <option key={value} value={value}>{value}</option>)}
            </select>
          </label>
        </>}

        <label className="crm-wide">Review notes
          <textarea name="notes" rows={3} maxLength={2000}
            required disabled={disabled} />
        </label>

        <label className="crm-wide company-verification-attestation">
          <input type="checkbox" name="attested" required disabled={disabled} />
          <span>I confirm that this manual registry observation is accurate.</span>
        </label>

        <div className="crm-actions">
          <button type="submit" disabled={disabled || !lookup}>
            Save CIN review
          </button>
        </div>
      </form>}
    </> : <p className="company-verification-note">
      {item.identifier
        ? "CIN registration and saved verification do not match. Contact an administrator."
        : "Save a CIN in company registration before reviewing it."}
    </p>}
  </section>;
}

function CinHistory({ record }) {
  return <section className="company-verification-history">
    <h3>CIN verification history</h3>
    {record.history?.length ? <ol className="company-verification-events">
      {record.history.map(entry => <li key={entry.id}>
        <strong>{entry.event} - {entry.status}</strong>
        <small>{dateTime(entry.createdAt)} - {entry.reviewerName}</small>
        {entry.cin && <p>CIN: {entry.cin}</p>}
        {entry.details?.notes && <p>{entry.details.notes}</p>}
      </li>)}
    </ol> : <p>No CIN review activity recorded.</p>}
  </section>;
}

function History({ view, disabled, onPage }) {
  const pageCount = Math.max(1, Math.ceil(view.total / view.pageSize));
  return <section className="company-verification-history">
    <h3>GSTIN verification history</h3>
    {view.history.length ? <>
      <ol className="company-verification-events">
        {view.history.map(entry => <li key={entry.id}>
          <div className="company-verification-event-heading">
            <div><strong>{entry.identifierType} · {entry.identifier}</strong><small>{dateTime(entry.createdAt)} · {entry.actorName} · Manual</small></div>
            <VerificationStatus status={entry.status} />
          </div>
          {!entry.currentRegistration && <small>Previous registration version</small>}
          {entry.source && <p><strong>Source:</strong> {entry.source}</p>}
          {entry.registryName && <p><strong>Registry name:</strong> {entry.registryName}</p>}
          {entry.reference && <p><strong>Evidence:</strong> {entry.reference}</p>}
          {entry.notes && <p>{entry.notes}</p>}
        </li>)}
      </ol>
      {pageCount > 1 && <div className="crm-actions">
        <button className="crm-secondary" disabled={disabled || view.page <= 1} onClick={() => onPage(view.page - 1)}>Previous</button>
        <span>Page {view.page} of {pageCount}</span>
        <button className="crm-secondary" disabled={disabled || view.page >= pageCount} onClick={() => onPage(view.page + 1)}>Next</button>
      </div>}
    </> : <p className="company-verification-note">No verification activity recorded.</p>}
  </section>;
}

function CompanyVerification({ companyId, disabled }) {
  const [page, setPage] = useState(1);
  const path = "/api/crm/company-verifications/" + companyId;
  const source = useData(path + "?page=" + page);
  const action = useAction();
  const view = source.data;
  const busy = disabled || source.loading || action.busy || Boolean(source.error);

  async function save(endpoint, body, notice) {
    if (await action.run(() => api(path + endpoint, { method: "POST", body }), notice)) {
      setPage(1);
      source.reload();
    }
  }

  async function saveCinReview(body) {
    const endpoint = "/api/crm/cin-verifications/" + companyId + "/review";

    if (await action.run(
      () => api(endpoint, { method: "POST", body }),
      "CIN review recorded."
    )) {
      source.reload();
    }
  }

  return <section className="company-verification">
    <header className="crm-panel-head">
      <div>
        <h3>Company verification</h3>
        <p>Manual registry review. HireFlow does not perform an automatic government database lookup here.</p>
      </div>
      <button className="crm-secondary" type="button" disabled={source.loading || action.busy} onClick={source.reload}>Refresh</button>
    </header>
    <Feedback notice={action.notice} />
    {source.loading && <p role="status">Loading verification…</p>}
    {source.error && <p role="alert" className="company-verification-error">{source.error.message}</p>}
    {view && <>
      <div className="company-verification-overall">
        <strong>Overall status</strong>
        <VerificationStatus status={view.overallStatus} />
        <small>Based on saved identifiers and current manual reviews only.</small>
      </div>
      <div className="company-verification-grid">
        {view.identifiers.map(item => item.identifierType === "CIN"
          ? <CinIdentifierCard
              key={item.identifierType + ":" + view.cinVerification.version}
              item={item}
              record={view.cinVerification}
              disabled={busy}
              onReview={saveCinReview} />
          : <IdentifierCard key={item.identifierType}
              item={item}
              registrationVersion={view.registrationVersion}
              disabled={busy}
              onRequest={identifierType => save("/request", {
                identifierType,
                registrationVersion: view.registrationVersion,
              }, "Manual verification requested.")}
              onReview={body => save("/review", body, "Review decision recorded.")} />)}

      </div>
      <History view={view} disabled={busy} onPage={setPage} />
      <CinHistory record={view.cinVerification} />
    </>}
  </section>;
}

export function CompanyRegistrationTabs({ companyId, registration, revision, disabled }) {
  const [tab, setTab] = useState("registration");
  const id = useId();
  function tabKey(event) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? "registration" : event.key === "End" ? "verification"
      : tab === "registration" ? "verification" : "registration";
    setTab(next);
    // Focus the selected tab without moving focus into the panel.
    event.currentTarget.parentElement.querySelector('[data-tab="' + next + '"]').focus();
  }
  return <section className="company-registration-tabs">
    <div className="company-verification-tabs" role="tablist" aria-label="Company registration and verification">
      {["registration", "verification"].map(name => <button key={name} type="button" data-tab={name}
        id={id + "-" + name + "-tab"} role="tab" aria-selected={tab === name}
        aria-controls={id + "-panel"} tabIndex={tab === name ? 0 : -1}
        className={tab === name ? "" : "crm-secondary"}
        onClick={() => setTab(name)} onKeyDown={tabKey}>
        {name === "registration" ? "Registration" : "Verification"}
      </button>)}
    </div>
    <div role="tabpanel" id={id + "-panel"} aria-labelledby={id + "-" + tab + "-tab"}>
      {tab === "registration" ? <CompanyRegistration id={companyId} registration={registration} details />
        : <CompanyVerification key={companyId + ":" + revision} companyId={companyId} disabled={disabled} />}
    </div>
  </section>;
}
