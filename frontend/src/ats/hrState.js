import { createContext } from "react";

export const NotificationRefresh = createContext(null);

export function formatAtsDate(value, user) {
  if (!value) return "—";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "—";
  const timeZone = user.timezone;
  const format = user.atsPreferences?.dateFormat;
  const hours = user.atsPreferences?.timeFormat;
  const hour12 = hours ? hours === "12h" : undefined;
  if (!format) return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone, hour12 }).format(date);
  const parts = new Intl.DateTimeFormat("en-GB", { year: "numeric", month: "2-digit", day: "2-digit", timeZone }).formatToParts(date);
  const { year, month, day } = Object.fromEntries(parts.map(part => [part.type, part.value]));
  const dateLabel = formatAtsCalendarDate(`${year}-${month}-${day}`, format);
  return `${dateLabel}, ${new Intl.DateTimeFormat(undefined, { timeStyle: "short", timeZone, hour12 }).format(date)}`;
}

export function formatAtsCalendarDate(value, format) {
  const [year, month, day] = value.split("-");
  if (!day) return value;
  if (format === "DD/MM/YYYY") return `${day}/${month}/${year}`;
  if (format === "MM/DD/YYYY") return `${month}/${day}/${year}`;
  return value;
}
