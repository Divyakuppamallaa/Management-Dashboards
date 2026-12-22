import { useState } from "react";

const normalize = value => (value ?? "").trim().toLowerCase();

export default function LeadConversionReview({ lead, records, busy, onConfirm, onClose }) {
  const [companyId, setCompanyId] = useState(lead.companyId || "");
  const [contactId, setContactId] = useState(lead.contactId || "");
  const companyName = normalize(lead.companyName);
  const companyMatches = records.companies.filter(row =>
    row.id === lead.companyId || (companyName && normalize(row.name) === companyName));
  const inferredCompany = companyId || companyMatches[0]?.id;
  const email = normalize(lead.email);
  const contactName = normalize(lead.contactName);
  const contactMatches = records.contacts.filter(row => row.companyId === inferredCompany &&
    (row.id === lead.contactId || (email && normalize(row.email) === email) ||
      (contactName && normalize(row.name) === contactName)));

  return <section className="crm-panel crm-editor" aria-label="Review lead conversion">
    <h2>Review lead conversion</h2>
    <p>{lead.name}</p>
    <form className="crm-form" onSubmit={event => {
      event.preventDefault();
      onConfirm({ companyId: companyId || null, contactId: contactId || null });
    }}>
      <label>Possible company matches
        <select value={companyId} onChange={event => {
          setCompanyId(event.target.value);
          setContactId("");
        }}>
          <option value="">Use standard company matching</option>
          {companyMatches.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
        </select>
      </label>
      <label>Possible contact matches
        <select value={contactId} onChange={event => setContactId(event.target.value)}>
          <option value="">Use standard contact matching</option>
          {contactMatches.map(row => <option key={row.id} value={row.id}>
            {row.name}{row.email ? ` · ${row.email}` : ""}
          </option>)}
        </select>
      </label>
      <div className="crm-actions">
        <button type="submit" disabled={busy}>Confirm conversion</button>
        <button type="button" className="crm-secondary" disabled={busy} onClick={onClose}>Cancel</button>
      </div>
    </form>
  </section>;
}
