/** Count of queued/running jobs, shown on the Settings nav item and the
 *  Settings > Jobs tab. */
export function JobsBadge({ count, compact }: { count: number; compact: boolean }) {
  if (count === 0) return null
  return (
    <span
      className={`inline-flex min-w-5 items-center justify-center rounded-full bg-blue-600 px-1.5 text-[11px] font-semibold leading-5 text-white tabular-nums ${
        compact ? 'absolute -right-2 -top-1.5' : 'ml-auto'
      }`}
    >
      {count}
    </span>
  )
}
