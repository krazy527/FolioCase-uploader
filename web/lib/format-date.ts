type DateStyle = "datetime" | "date" | "time";

/** Formats a timestamp for display; missing or unparseable values show the fallback instead of "Invalid Date". */
export function formatDate(value: unknown, style: DateStyle = "datetime", fallback = "—"): string {
  if (value === null || value === undefined || value === "") return fallback;
  const time = value instanceof Date ? value.getTime() : Date.parse(String(value));
  if (!Number.isFinite(time)) return fallback;
  const date = new Date(time);
  if (style === "date") return date.toLocaleDateString();
  if (style === "time") return date.toLocaleTimeString();
  return date.toLocaleString();
}
