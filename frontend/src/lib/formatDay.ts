// A day like "Jan 8, 2027", from a date ("2027-01-08") or a moment in time. A plain date is the same
// day everywhere, so it isn't moved to the browser's time zone.
export function formatDay(value: string): string {
  return new Date(value).toLocaleDateString('en-US', {
    dateStyle: 'medium',
    timeZone: value.includes('T') ? undefined : 'UTC',
  })
}
