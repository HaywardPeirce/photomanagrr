import type { ReactNode } from 'react'
import { useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { listAlbumPhotos, listPhotos, type AlbumMode } from '../api/client'
import { useFilterState } from '../lib/useFilterState'
import { useSelection } from '../lib/useSelection'
import { useActiveJobs } from '../lib/useJobs'
import { isPhotoProcessing } from '../lib/photoProcessing'
import { useMediaQuery } from '../lib/useMediaQuery'
import { FilterDrawer } from '../components/FilterDrawer'
import { PhotoGrid } from '../components/PhotoGrid'
import { PhotoDetailOverlay } from '../components/PhotoDetailOverlay'
import { BulkActionBar } from '../components/BulkActionBar'

interface PhotoBrowserProps {
  basePath: string
  albumId?: number
  albumMode?: AlbumMode
  emptyStateExtra?: ReactNode
}

/** Shared photo grid + filters + selection + detail-overlay experience used by
 * both the top-level Library view and album-scoped views (Albums spec: "reuse
 * the same grid component as the Library view"). `albumId` scopes the photo
 * query and adds an album-specific bulk action; everything else is identical. */
export function PhotoBrowser({ basePath, albumId, albumMode, emptyStateExtra }: PhotoBrowserProps) {
  const { photoId } = useParams()
  const navigate = useNavigate()
  const isMobile = useMediaQuery('(max-width: 768px)')
  const { filters, setFilter, clearFilter, clearAll } = useFilterState()
  const { data: activeJobs } = useActiveJobs()
  const [density, setDensity] = useState(isMobile ? 3 : 5)

  const personIds = useMemo(
    () =>
      filters.person
        ? filters.person
            .split(',')
            .filter(Boolean)
            .map(Number)
        : undefined,
    [filters.person],
  )

  const { data, isLoading } = useQuery({
    queryKey: albumId ? ['album-photos', albumId, filters] : ['photos', filters],
    queryFn: () =>
      albumId
        ? listAlbumPhotos(albumId, {
            q: filters.q || undefined,
            from: filters.from || undefined,
            to: filters.to || undefined,
            format: filters.format || undefined,
            person: personIds,
            together: (personIds?.length ?? 0) > 1 && filters.together === '1' ? true : undefined,
            tag: filters.tag || undefined,
            location: filters.location || undefined,
            sort: filters.sort || undefined,
            page_size: 200,
          })
        : listPhotos({
            q: filters.q || undefined,
            from: filters.from || undefined,
            to: filters.to || undefined,
            format: filters.format || undefined,
            person: personIds,
            together: (personIds?.length ?? 0) > 1 && filters.together === '1' ? true : undefined,
            tag: filters.tag || undefined,
            location: filters.location || undefined,
            sort: filters.sort || undefined,
            page_size: 200,
          }),
    // Refresh while photos are still being processed (so spinners clear by
    // themselves) or any job is running (so a scan's new photos show up as
    // they're found).
    refetchInterval: (query) =>
      query.state.data?.items.some(isPhotoProcessing) || (activeJobs?.length ?? 0) > 0
        ? 2000
        : false,
  })

  const photos = useMemo(() => data?.items ?? [], [data])
  const orderedIds = useMemo(() => photos.map((p) => p.id), [photos])
  const selection = useSelection(orderedIds)

  const currentSearch = typeof window !== 'undefined' ? window.location.search : ''

  function openPhoto(id: number) {
    navigate(`${basePath}/${id}${currentSearch}`)
  }

  function navigateSibling(direction: 'prev' | 'next') {
    if (!photoId) return
    const currentIndex = orderedIds.indexOf(Number(photoId))
    if (currentIndex === -1) return
    const nextIndex = direction === 'prev' ? currentIndex - 1 : currentIndex + 1
    const nextId = orderedIds[nextIndex]
    if (nextId !== undefined) navigate(`${basePath}/${nextId}${currentSearch}`)
  }

  return (
    <div className="flex h-full flex-col">
      <FilterDrawer filters={filters} onChange={setFilter} onClear={clearFilter} onClearAll={clearAll} />

      <div className="flex shrink-0 items-center justify-between px-4 py-2 text-xs text-gray-500">
        <span>{isLoading ? 'Loading…' : `${data?.total ?? 0} photo(s)`}</span>
        <label className="flex items-center gap-2">
          Size
          <input
            type="range"
            min={2}
            max={8}
            value={density}
            onChange={(e) => setDensity(Number(e.target.value))}
          />
        </label>
      </div>

      <div className="min-h-0 flex-1">
        <PhotoGrid
          photos={photos}
          columnCount={density}
          selected={selection.selected}
          isSelecting={selection.isSelecting}
          onOpen={(photo) => openPhoto(photo.id)}
          onToggle={selection.toggle}
          onRangeSelect={selection.selectRange}
          onLongPressStart={selection.enterSelectionMode}
          emptyStateExtra={emptyStateExtra}
        />
      </div>

      {selection.isSelecting && (
        <BulkActionBar
          photoIds={Array.from(selection.selected)}
          onDone={selection.clear}
          albumId={albumId}
          albumMode={albumMode}
        />
      )}

      {photoId && (
        <PhotoDetailOverlay
          photoId={Number(photoId)}
          backHref={`${basePath}${currentSearch}`}
          onNavigateSibling={navigateSibling}
        />
      )}
    </div>
  )
}
