/** The backend stores and returns naive UTC timestamps ("2026-11-29T18:36:05",
 *  no offset -- see backend/app/db/utcnow.py), which `new Date()` would read
 *  as local time. Use this for any server-generated timestamp. Not for
 *  photo capture dates, which are wall-clock times with no zone. */
export function parseServerDate(iso: string): Date {
  return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : `${iso}Z`)
}

/** "just now", "5 min ago", "3 h ago", "2 d ago" -- for activity timestamps,
 *  shown next to the absolute time. */
export function formatRelative(date: Date, now: number = Date.now()): string {
  const seconds = Math.round((now - date.getTime()) / 1000)
  if (seconds < 45) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return `${Math.round(hours / 24)} d ago`
}
