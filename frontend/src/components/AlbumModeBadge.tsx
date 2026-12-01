import type { AlbumMode } from '../api/client'

interface AlbumModeBadgeProps {
  mode: AlbumMode
}

// Every album is in photomanagrr, so only the optional Plex visibility gets
// a badge; albums that aren't in Plex show nothing.
export function AlbumModeBadge({ mode }: AlbumModeBadgeProps) {
  if (mode !== 'plex_visible') return null
  return (
    <span className="inline-flex shrink-0 rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-700 dark:bg-green-950 dark:text-green-300">
      Plex
    </span>
  )
}
