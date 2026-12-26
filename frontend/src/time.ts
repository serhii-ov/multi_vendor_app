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
