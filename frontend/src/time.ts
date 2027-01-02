/** Dates and times in the time zone of a business, which may differ from the browser's. */

/** How far the clocks of `zone` are ahead of UTC at this moment, in milliseconds. */
function offsetAt(moment: number, zone: string): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: zone, hourCycle: "h23",
    year: "numeric", month: "numeric", day: "numeric",
    hour: "numeric", minute: "numeric", second: "numeric",
  }).formatToParts(moment);
  const get = (type: string) => Number(parts.find((part) => part.type === type)?.value);
  const clock = Date.UTC(
    get("year"), get("month") - 1, get("day"), get("hour"), get("minute"), get("second"),
  );
  return clock - Math.floor(moment / 1000) * 1000;
}

/** "2026-07-01T09:00" (from <input type="datetime-local">) on the clocks of `zone`, as ISO in UTC. */
export function zonedToIso(local: string, zone: string): string {
  const clock = Date.parse(`${local}Z`);
  // The offset depends on the moment we are looking for, so guess and correct once.
  // This matters only within hours of a change to or from summer time.
  const guess = clock - offsetAt(clock, zone);
  return new Date(clock - offsetAt(guess, zone)).toISOString();
}

/** "1 Jul 2026, 09:00" on the clocks of `zone`. */
export const formatInZone = (iso: string, zone: string) =>
  new Date(iso).toLocaleString("en-GB", { timeZone: zone, dateStyle: "medium", timeStyle: "short" });

/** "09:00" on the clocks of `zone`. */
export const formatTimeInZone = (iso: string, zone: string) =>
  new Date(iso).toLocaleTimeString("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit" });

/** The day in `zone`, as "2027-01-31": Swedish dates are written the way <input type="date"> needs. */
export const dayInZone = (iso: string | Date, zone: string) =>
  new Date(iso).toLocaleDateString("sv-SE", { timeZone: zone });

export const todayInZone = (zone: string) => dayInZone(new Date(), zone);

/** The day `days` after `date`, both as "2027-01-31". */
export const addDays = (date: string, days: number) =>
  new Date(Date.parse(date) + days * 86_400_000).toISOString().slice(0, 10);
