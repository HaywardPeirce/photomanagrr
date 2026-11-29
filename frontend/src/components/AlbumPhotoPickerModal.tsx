import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import { addPhotosToAlbum, listAlbumPhotos, listPhotos } from '../api/client'
import { useSelection } from '../lib/useSelection'
import { PhotoGrid } from './PhotoGrid'

interface AlbumPhotoPickerModalProps {
  albumId: number
  onClose: () => void
}

export function AlbumPhotoPickerModal({ albumId, onClose }: AlbumPhotoPickerModalProps) {
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [onClose])

  // Fetched separately (not from the search results below) so membership
  // stays correct even as the search query changes.
  const { data: memberData } = useQuery({
    queryKey: ['album-photos', albumId, 'all-for-picker'],
    queryFn: () => listAlbumPhotos(albumId, { page_size: 500 }),
  })
  const memberIds = useMemo(() => new Set((memberData?.items ?? []).map((p) => p.id)), [memberData])

  const { data, isLoading } = useQuery({
    queryKey: ['photo-picker', search],
    queryFn: () => listPhotos({ q: search || undefined, page_size: 200 }),
  })

  // Photos already in the album are excluded -- this picker is only for
  // adding new ones, not for reviewing/removing existing membership.
  const availablePhotos = useMemo(
    () => (data?.items ?? []).filter((p) => !memberIds.has(p.id)),
    [data, memberIds],
  )
  const orderedIds = useMemo(() => availablePhotos.map((p) => p.id), [availablePhotos])
  const selection = useSelection(orderedIds)

  const addMutation = useMutation({
    mutationFn: () => addPhotosToAlbum(albumId, Array.from(selection.selected)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['album-photos', albumId] })
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      onClose()
    },
  })

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="flex h-[80vh] w-full max-w-3xl flex-col rounded-xl bg-white shadow-xl dark:bg-gray-900">
        <div className="flex shrink-0 items-center justify-between border-b border-gray-200 px-5 py-4 dark:border-gray-800">
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">Add photos</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
            aria-label="Close"
          >
            <X className="h-4 w-4" strokeWidth={2} />
          </button>
        </div>

        <div className="shrink-0 border-b border-gray-200 p-3 dark:border-gray-800">
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400"
              strokeWidth={2}
            />
            <input
              type="text"
              autoFocus
              placeholder="Search photos…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full rounded-lg border border-gray-300 py-2 pl-9 pr-3 text-sm dark:border-gray-700 dark:bg-gray-800"
            />
          </div>
        </div>

        <div className="min-h-0 flex-1">
          {isLoading && <p className="p-4 text-sm text-gray-400">Loading…</p>}
          {!isLoading && availablePhotos.length === 0 && (
            <p className="p-4 text-sm text-gray-400">
              {search
                ? 'No matching photos.'
                : 'Every photo in your library is already in this album.'}
            </p>
          )}
          {!isLoading && availablePhotos.length > 0 && (
            <PhotoGrid
              photos={availablePhotos}
              columnCount={5}
              selected={selection.selected}
              isSelecting
              onOpen={() => {}}
              onToggle={selection.toggle}
              onRangeSelect={selection.selectRange}
              onLongPressStart={selection.enterSelectionMode}
            />
          )}
        </div>

        <div className="flex shrink-0 items-center justify-between border-t border-gray-200 px-5 py-4 dark:border-gray-800">
          <span className="text-sm text-gray-500">{selection.selected.size} selected</span>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={selection.selected.size === 0 || addMutation.isPending}
              onClick={() => addMutation.mutate()}
              className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {addMutation.isPending
                ? 'Adding…'
                : `Add ${selection.selected.size ? selection.selected.size + ' ' : ''}photo(s)`}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
