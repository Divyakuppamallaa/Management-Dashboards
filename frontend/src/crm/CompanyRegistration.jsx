import { useState } from "react";

import { fields, load } from "./companyRegistrationData";

function localToday() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function RegistrationInput({ field, initial }) {
  const { key, label, type, pattern, limit, upper } = field;
  const [error, setError] = useState("");
  function validate(input, show) {
    if (upper) input.value = input.value.trim().toUpperCase();
    let message = "";
    if (input.value && pattern && !pattern.test(input.value)) message = field.error;
    if (type === "date" && input.value > localToday()) message = "Choose today or an earlier incorporation date.";
    input.setCustomValidity(message);
    if (show || !message) setError(message);
  }
  const id = "reg-" + key;
  return <label htmlFor={id}>{label}
    <input id={id} type={type || "text"} maxLength={limit} defaultValue={initial}
      max={type === "date" ? localToday() : undefined} aria-invalid={Boolean(error)}
      aria-describedby={error ? id + "-error" : undefined}
      onInput={e => validate(e.currentTarget, Boolean(error))}
      onBlur={e => validate(e.currentTarget, true)}
      onInvalid={e => setError(e.currentTarget.validationMessage)} />
    {error && <small id={id + "-error"} role="alert">{error}</small>}
  </label>;
}

export function CompanyRegistration({ id, registration, details = false }) {
  const data = registration ?? load(id);
  if (!data) return <p className="crm-wide" role="alert">Company registration details could not be read from this browser.</p>;
  if (details) return <section><h3>Company registration</h3>
    <dl className="crm-details">{fields.map(({ key, label }) =>
      <div key={key}><dt>{label}</dt><dd>{data[key] || "—"}</dd></div>)}</dl></section>;
  return <fieldset className="crm-wide"><legend>Company registration</legend>
    <small>Optional. Save the company to store these details in HireFlow.</small>
    <div className="crm-form">{fields.map(field =>
      <RegistrationInput key={field.key} field={field} initial={data[field.key] || ""} />)}</div>
  </fieldset>;
}
