/** The backend stores and returns naive UTC timestamps ("2026-11-29T18:36:05",
 *  no offset -- see backend/app/db/utcnow.py), which `new Date()` would read
 *  as local time. Use this for any server-generated timestamp. Not for
 *  photo capture dates, which are wall-clock times with no zone. */
export function parseServerDate(iso: string): Date {
  return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : `${iso}Z`)
}

/** 0:42, 12:05, 1:02:03 */
export function formatElapsed(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000))
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = String(totalSeconds % 60).padStart(2, '0')
  return hours > 0
    ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}`
    : `${minutes}:${seconds}`
}
