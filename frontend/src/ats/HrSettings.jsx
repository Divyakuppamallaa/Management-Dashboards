import { useState } from "react";
import { api } from "../api";
import { Feedback } from "../Auth";
import { useAction } from "../hooks";
import { roleNames, useAuth } from "../session";
import PasswordSettings from "../PasswordSettings";
import { Dropdown } from "./HrControls";

const categories = [
  ["application", "Application updates"], ["interview", "Interview updates and invitations"],
  ["referral", "Referral updates"], ["job", "Job updates"], ["system", "System notifications"],
];

const interviewerCategories = [
  ["interviewAssignment", "Interview assignments"], ["interviewSchedule", "Interview schedule changes"],
];

function defaults(user) {
  return { timezone: user.timezone, notify: user.notify,
    dateFormat: user.atsPreferences?.dateFormat ?? "", timeFormat: user.atsPreferences?.timeFormat ?? "", inApp: user.atsPreferences?.inApp ?? {} };
}

export default function HrSettings() {
  const { user, setUser } = useAuth();
  const interviewer = user.role === "INTERVIEWER";
  const [draft, setDraft] = useState(() => defaults(user));
  const action = useAction();
  const [offsetDate] = useState(() => new Date());
  const zones = [...new Set(["UTC", "Asia/Kolkata", "Asia/Dubai", "Asia/Tokyo", "Europe/London", "America/New_York",
    user.timezone, ...(Intl.supportedValuesOf?.("timeZone") ?? [])])];
  const options = zones.map(value => {
    const offset = new Intl.DateTimeFormat("en", { timeZone: value, timeZoneName: "shortOffset" })
      .formatToParts(offsetDate).find(part => part.type === "timeZoneName")?.value.replace("GMT", "UTC");
    return { value, label: offset ? `${value} (${offset})` : value };
  });
  const formats = [
    { value: "", label: "Browser default" },
    ...["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"].map(value => ({ value, label: value })),
  ];

  function update(field, value) {
    setDraft(current => ({ ...current, [field]: value }));
  }

  function save(event) {
    event.preventDefault();
    action.run(async () => {
      const { timezone, notify, dateFormat, timeFormat, inApp } = draft;
      const saved = await api("/api/auth/preferences", {
        method: "PUT", body: { timezone, notify, atsPreferences: { dateFormat: dateFormat || null, timeFormat: timeFormat || null, inApp } },
      });
      setUser(saved);
      setDraft(defaults(saved));
    }, "Preferences saved.");
  }

  return <div className="hr-module">
    <header className="crm-heading"><div><h1>ATS Settings</h1><p>Manage how HireFlow displays dates and sends in-app updates.</p></div></header>
    <Feedback notice={action.notice} />
    <form className="hr-settings" onSubmit={save}>
      <section className="crm-panel"><h2>General Preferences</h2>
        <Dropdown label="Date format" value={draft.dateFormat} options={formats} disabled={action.busy}
          onChange={value => update("dateFormat", value)} />
        {interviewer && <Dropdown label="Time format" value={draft.timeFormat} disabled={action.busy}
          options={[{ value: "", label: "Browser default" }, { value: "12h", label: "12-hour" }, { value: "24h", label: "24-hour" }]}
          onChange={value => update("timeFormat", value)} />}
      </section>
      <section className="crm-panel"><h2>Time Zone and Regional Settings</h2>
        <Dropdown label="Time zone" value={draft.timezone} options={options} searchable disabled={action.busy}
          onChange={value => update("timezone", value)} />
      </section>
      <section className="crm-panel hr-settings-wide"><h2>Notification Preferences</h2>
        <label className="hr-check"><input type="checkbox" checked={draft.notify} disabled={action.busy}
          onChange={event => update("notify", event.target.checked)} /> Receive in-app recruitment notifications</label>
        <fieldset disabled={action.busy || !draft.notify}><legend>In-app categories</legend>
          {(interviewer ? interviewerCategories : categories).map(([key, label]) => <label className="hr-check" key={key}>
            <input type="checkbox" checked={draft.inApp[key] ?? (interviewer ? draft.inApp.interview : undefined) ?? true}
              onChange={event => update("inApp", { ...draft.inApp, [key]: event.target.checked })} /> {label}
          </label>)}
        </fieldset>
      </section>
      <section className="crm-panel hr-settings-wide"><h2>Account Preferences</h2>
        <dl className="hr-account"><div><dt>Name</dt><dd>{user.name}</dd></div>
          <div><dt>Email</dt><dd>{user.email}</dd></div><div><dt>Role</dt><dd>{roleNames[user.role]}</dd></div></dl>
      </section>
      <div className="crm-actions hr-settings-wide">
        <button disabled={action.busy}>{action.busy ? "Saving…" : "Save preferences"}</button>
        <button type="button" className="crm-secondary" disabled={action.busy}
          onClick={() => { setDraft(defaults(user)); action.clear(); }}>Reset</button>
      </div>
    </form>
    {interviewer && <PasswordSettings cancelVariant="primary" />}
  </div>;
}
