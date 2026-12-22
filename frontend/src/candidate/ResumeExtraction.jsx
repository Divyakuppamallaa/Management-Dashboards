import { api } from "../api";
import { Feedback } from "../Auth";
import { formValues, useAction } from "../hooks";

const fields = [
  ["name", "Name"], ["email", "Email", "email"], ["phone", "Phone", "tel"],
  ["skills", "Skills (comma separated)", "textarea"], ["education", "Education", "textarea"],
  ["experience", "Work experience", "textarea"], ["yearsExperience", "Years of experience", "number"],
];

function Information({ info }) {
  if (!info) return <p className="ats-help">No structured information yet.</p>;
  return <dl className="crm-details">{fields.map(([key, label]) => <div key={key}>
    <dt>{label}</dt><dd>{Array.isArray(info[key]) ? (info[key].join(", ") || "—") : (info[key] ?? "—")}</dd>
  </div>)}</dl>;
}

export default function ResumeExtraction({ parsing, path, resumeId, canEdit, reload }) {
  const action = useAction({ successDuration: 5000 });
  const status = parsing?.status ?? "Not parsed";
  const information = parsing?.reviewed ?? parsing?.extracted ?? {};
  const versionQuery = resumeId ? `?resume_id=${encodeURIComponent(resumeId)}` : "";
  return <details className="ats-history">
    <summary>Resume parsing · {status}{parsing?.reviewedAt && " · Reviewed"}</summary>
    {parsing?.message && <p className="ats-help">{parsing.message}</p>}
    <Feedback notice={action.notice} />
    {canEdit && status !== "Parsed" && <button type="button" className="crm-secondary" disabled={action.busy}
      onClick={() => action.run(async () => { await api(`${path}/parse${versionQuery}`, { method: "POST" }); reload(); }, "Resume parsing finished.")}>Extract information</button>}
    {parsing?.reviewed && <><h4>Original extraction</h4><Information info={parsing.extracted} /></>}
    {canEdit ? <form key={JSON.stringify(information)} className="crm-form" onSubmit={event => {
      event.preventDefault();
      const values = formValues(event.currentTarget);
      values.skills = (values.skills || "").split(/[,;\n]+/).map(value => value.trim()).filter(Boolean);
      action.run(async () => { await api(`${path}/extraction${versionQuery}`, { method: "PUT", body: values }); reload(); }, "Extracted information reviewed.");
    }}>
      <p className="crm-wide ats-help">Check the extracted values against the document. Saving a review keeps the original extraction and the uploaded file.</p>
      {fields.map(([key, label, type]) => <label key={key} className={type === "textarea" ? "crm-wide" : undefined}>{label}
        {type === "textarea" ? <textarea name={key} rows={3} maxLength={20000} defaultValue={Array.isArray(information[key]) ? information[key].join(", ") : information[key] || ""} />
          : <input name={key} type={type || "text"} min={type === "number" ? 0 : undefined} max={type === "number" ? 100 : undefined}
              step={type === "number" ? "0.01" : undefined} maxLength={300} defaultValue={information[key] ?? ""} />}
      </label>)}
      <div className="crm-actions"><button disabled={action.busy}>Save extraction review</button></div>
    </form> : <Information info={parsing?.reviewed ?? parsing?.extracted} />}
  </details>;
}
