import { ErrorState } from "../components/shared/ErrorState";
import { LoadingState } from "../components/shared/LoadingState";
import { useState } from "react";
import { api } from "../api";
import { useData } from "../hooks";
import { CrmContext } from "./crmContext";

export function CrmProvider({ children }) {
  const source = useData("/api/crm/workspace");
  const [revision, setRevision] = useState(0);
  function refresh() {
    source.reload();
    setRevision(value => value + 1);
  }
  async function change(path, options) {
    const result = await api(path, options);
    refresh();
    return result;
  }
  const value = {
    records: source.data,
    refreshing: source.loading,
    revision,
    refresh,
    save: (group, id, body) => change(`/api/${group}/${id || ""}`, { method: id ? "PUT" : "POST", body }),
    saveRegisteredCompany: (id, company, registration) => change(`/api/crm/company-registrations/${id || ""}`,
      { method: id ? "PUT" : "POST", body: { company, registration } }),
    remove: (group, id) => change(`/api/${group}/${id}`, { method: "DELETE" }),
    convert: (lead, matches) => change(`/api/leads/${lead.id}/convert`, { method: "POST", body: matches }),
    moveRequirement: (id, status) => change(`/api/requirements/${id}/status`, { method: "POST", body: { status } }),
    createJob: id => change(`/api/requirements/${id}/job`, { method: "POST" }),
    saveSettings: body => change("/api/crm/settings", { method: "PUT", body }),
  };
  if (!source.data) {
    return <main className="crm platform-loading">
      {source.error ? <ErrorState title="Unable to load CRM records" message={source.error.message} onRetry={refresh} /> : <LoadingState message="Loading CRM records..." />}
    </main>;
  }
  return <CrmContext.Provider value={value}>
    {source.error && <div className="crm platform-error" role="alert">
      <span>Could not refresh CRM records. {source.error.message}</span><button onClick={refresh}>Try again</button>
    </div>}
    {children}
  </CrmContext.Provider>;
}
