// Date presets shared by ATS reports and dashboards. Calendar days are taken in the
// viewer's configured time zone; the API converts them back using the same zone.
export const datePresets = [
  ["all", "All dates"], ["today", "Today"], ["week", "Last 7 days"], ["month", "Last 30 days"],
  ["current", "This month"], ["year", "This year"], ["custom", "Custom date range"],
].map(([value, label]) => ({ value, label }));

export function zonedToday(timezone) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const { year, month, day } = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return { year, month, day, iso: `${year}-${month}-${day}` };
}

export function getRange(preset, custom, timezone) {
  if (preset === "all") return ["", ""];
  if (preset === "custom") return custom;
  const { year, month, iso: end } = zonedToday(timezone);
  if (preset === "today") return [end, end];
  if (preset === "current") {
    const lastDay = String(new Date(Date.UTC(Number(year), Number(month), 0)).getUTCDate()).padStart(2, "0");
    return [`${year}-${month}-01`, `${year}-${month}-${lastDay}`];
  }
  if (preset === "year") return [`${year}-01-01`, `${year}-12-31`];
  const start = new Date(`${end}T00:00:00Z`);
  start.setUTCDate(start.getUTCDate() - (preset === "week" ? 6 : 29));
  return [start.toISOString().slice(0, 10), end];
}
