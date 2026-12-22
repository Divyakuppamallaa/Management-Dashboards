import { Feedback } from "../../Auth";
import { admins, useAuth } from "../../session";
import { formValues, useAction } from "../../hooks";
import { useCrm } from "../crmContext";
import { money } from "../format";

export default function SettingsDashboard() {
  const { user } = useAuth();
  const { records, saveSettings, refreshing } = useCrm();
  const action = useAction();
  const editable = admins.includes(user.role);
  let savedBrowserRecords = "";
  try { savedBrowserRecords = localStorage.getItem("hireflow-crm-demo-v1") || ""; } catch { /* Browser storage is optional. */ }

  function exportLegacy() {
    const url = URL.createObjectURL(new Blob([savedBrowserRecords], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "hireflow-browser-records.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <>
    <header className="crm-heading"><div><h1>CRM Settings</h1><p>Manage shared CRM preferences.</p></div></header>
    <Feedback notice={action.notice} />
    <section className="crm-panel crm-editor"><h2>Workspace preferences</h2>
      {editable ? <form className="crm-form" onSubmit={event => {
        event.preventDefault();
        const values = formValues(event.currentTarget);
        action.run(() => {
          if (!values.owner) throw new Error("Enter a workspace owner.");
          return saveSettings(values);
        }, "Preferences saved.");
      }}>
        <label>Workspace owner<input name="owner" required maxLength={200} defaultValue={records.settings.owner} /></label>
        <label>Monthly sales target (INR)<input name="monthlyTarget" type="number" min="0" max="999999999999.99" step="0.01" required defaultValue={records.settings.monthlyTarget} /></label>
        <div className="crm-actions"><button disabled={action.busy || refreshing}>Save preferences</button></div>
      </form> : <dl className="crm-details"><div><dt>Workspace owner</dt><dd>{records.settings.owner}</dd></div>
        <div><dt>Monthly sales target</dt><dd>{money(records.settings.monthlyTarget)}</dd></div></dl>}
    </section>
    {savedBrowserRecords && <section className="crm-panel"><div className="crm-panel-head">
      <div><h2>Previous browser records</h2><p>Export the records saved by the earlier version for review.</p></div>
      <button className="crm-secondary" onClick={exportLegacy}>Export browser records</button>
    </div></section>}
  </>;
}
