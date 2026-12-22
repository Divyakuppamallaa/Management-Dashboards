export const fields = [
  { key: "gstin", label: "GSTIN", limit: 15, upper: true,
    pattern: /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[A-Z0-9]$/,
    error: "Enter a 15-character GSTIN, for example 27ABCDE1234F1Z5." },
  { key: "cin", label: "Corporate Identification Number (CIN)", limit: 21, upper: true,
    pattern: /^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$/,
    error: "Enter a 21-character CIN, for example U72900KA2020PTC123456." },
  { key: "registeredName", label: "Registered company name", limit: 200 },
  { key: "incorporatedOn", label: "Date of incorporation", type: "date" },
  { key: "registeredOffice", label: "Registered office address", limit: 500 },
];

function storageKey(id) {
  return "hireflow:company-registration:v1:" + id;
}

export function load(id) {
  if (!id) return {};
  try {
    return JSON.parse(localStorage.getItem(storageKey(id)) || "{}") || {};
  } catch {
    return null;
  }
}

export function readRegistrationForm(form) {
  return Object.fromEntries(fields.map(({ key }) => [key, form.elements.namedItem("reg-" + key).value.trim() || null]));
}
