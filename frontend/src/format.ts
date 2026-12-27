/** "2026-12-24" to "24 Dec 2026" */
export function shortDate(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** "HDFC Mid Cap Fund" to "Mid Cap" */
export function shortName(name: string): string {
  return name.replace(/^HDFC /, "").replace(/ Fund$/, "");
}
