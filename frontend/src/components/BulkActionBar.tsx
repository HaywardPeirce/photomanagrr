import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { bulkConvertPhotos, removePhotosFromAlbum, type AlbumMode } from '../api/client'
import { BulkTagModal } from './BulkTagModal'
import { AddToAlbumModal } from './AddToAlbumModal'

interface BulkActionBarProps {
  photoIds: number[]
  onDone: () => void
  albumId?: number
  albumMode?: AlbumMode
}

export function BulkActionBar({ photoIds, onDone, albumId, albumMode }: BulkActionBarProps) {
  const [format, setFormat] = useState<'JPEG' | 'AVIF'>('JPEG')
  const [tagModalOpen, setTagModalOpen] = useState(false)
  const [addToAlbumOpen, setAddToAlbumOpen] = useState(false)
  const queryClient = useQueryClient()

  const convertMutation = useMutation({
    mutationFn: () => bulkConvertPhotos(photoIds, { format }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
      onDone()
    },
  })

  const removeFromAlbumMutation = useMutation({
    mutationFn: () => removePhotosFromAlbum(albumId!, photoIds),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['album-photos', albumId] })
      queryClient.invalidateQueries({ queryKey: ['albums'] })
      onDone()
    },
  })

  return (
    <>
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2.5 border-t border-gray-200 bg-white px-4 py-3.5 dark:border-gray-800 dark:bg-gray-950">
        <span className="text-sm font-medium">{photoIds.length} selected</span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setTagModalOpen(true)}
            className="rounded-lg border border-gray-300 px-3.5 py-2 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Tag / people / location
          </button>
          {albumId ? (
            <button
              type="button"
              disabled={removeFromAlbumMutation.isPending}
              onClick={() => removeFromAlbumMutation.mutate()}
              className="rounded-lg border border-gray-300 px-3.5 py-2 text-xs font-medium hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:hover:bg-gray-800"
            >
              {removeFromAlbumMutation.isPending
                ? 'Removing…'
                : albumMode === 'tool_only'
                  ? 'Remove from album'
                  : 'Remove (unexport)'}
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setAddToAlbumOpen(true)}
              className="rounded-lg border border-gray-300 px-3.5 py-2 text-xs font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
            >
              Add to album
            </button>
          )}
          <select
            value={format}
            onChange={(e) => setFormat(e.target.value as 'JPEG' | 'AVIF')}
            className="rounded-lg border border-gray-300 px-2.5 py-2 text-xs dark:border-gray-700 dark:bg-gray-900"
          >
            <option value="JPEG">JPEG</option>
            <option value="AVIF">AVIF</option>
          </select>
          <button
            type="button"
            disabled={convertMutation.isPending}
            onClick={() => convertMutation.mutate()}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {convertMutation.isPending ? 'Queuing…' : 'Convert'}
          </button>
          <button
            type="button"
            onClick={onDone}
            className="rounded-lg bg-gray-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-gray-700 dark:bg-gray-100 dark:text-gray-900"
          >
            Done
          </button>
        </div>
      </div>

      {tagModalOpen && <BulkTagModal photoIds={photoIds} onClose={() => setTagModalOpen(false)} />}
      {addToAlbumOpen && (
        <AddToAlbumModal photoIds={photoIds} onClose={() => setAddToAlbumOpen(false)} />
      )}
    </>
  )
}
