import type { ReactNode } from 'react'
import { useRef } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { FileX, ImageOff } from 'lucide-react'
import { derivativeFileUrl, type Photo } from '../api/client'
import { PhotoProcessingOverlay } from './PhotoProcessingState'

interface PhotoGridProps {
  photos: Photo[]
  columnCount: number
  selected: Set<number>
  isSelecting: boolean
  onOpen: (photo: Photo) => void
  onToggle: (id: number) => void
  onRangeSelect: (id: number) => void
  onLongPressStart: (id: number) => void
  emptyStateExtra?: ReactNode
}

const ROW_HEIGHT = 196
const LONG_PRESS_MS = 500

export function PhotoGrid({
  photos,
  columnCount,
  selected,
  isSelecting,
  onOpen,
  onToggle,
  onRangeSelect,
  onLongPressStart,
  emptyStateExtra,
}: PhotoGridProps) {
  const parentRef = useRef<HTMLDivElement>(null)
  const longPressTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const rowCount = Math.ceil(photos.length / columnCount)

  const rowVirtualizer = useVirtualizer({
    count: rowCount,
    getScrollElement: () => parentRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 4,
  })

  function handleClick(e: React.MouseEvent, photo: Photo) {
    if (e.shiftKey) {
      e.preventDefault()
      onRangeSelect(photo.id)
    } else if (e.metaKey || e.ctrlKey) {
      e.preventDefault()
      onToggle(photo.id)
    } else if (isSelecting) {
      onToggle(photo.id)
    } else {
      onOpen(photo)
    }
  }

  function handleTouchStart(photo: Photo) {
    longPressTimer.current = setTimeout(() => onLongPressStart(photo.id), LONG_PRESS_MS)
  }

  function handleTouchEnd() {
    if (longPressTimer.current) clearTimeout(longPressTimer.current)
  }

  if (photos.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-gray-400">
        <p>No photos found.</p>
        {emptyStateExtra}
      </div>
    )
  }

  return (
    <div ref={parentRef} className="h-full overflow-auto px-4 pb-6">
      <div style={{ height: rowVirtualizer.getTotalSize(), position: 'relative' }}>
        {rowVirtualizer.getVirtualItems().map((virtualRow) => {
          const rowPhotos = photos.slice(
            virtualRow.index * columnCount,
            virtualRow.index * columnCount + columnCount,
          )
          return (
            <div
              key={virtualRow.key}
              className="absolute inset-x-0 grid gap-3"
              style={{
                top: virtualRow.start,
                height: virtualRow.size,
                gridTemplateColumns: `repeat(${columnCount}, minmax(0, 1fr))`,
              }}
            >
              {rowPhotos.map((photo) => {
                const isSelected = selected.has(photo.id)
                return (
                  <button
                    key={photo.id}
                    type="button"
                    onClick={(e) => handleClick(e, photo)}
                    onTouchStart={() => handleTouchStart(photo)}
                    onTouchEnd={handleTouchEnd}
                    className={`group relative flex flex-col overflow-hidden rounded-xl border text-left transition-shadow ${
                      isSelected
                        ? 'border-blue-500 ring-2 ring-blue-500'
                        : 'border-gray-200 hover:shadow-md dark:border-gray-800'
                    }`}
                  >
                    <div className="relative flex aspect-square items-center justify-center overflow-hidden bg-gray-100 dark:bg-gray-900">
                      {photo.thumbnail_derivative_id ? (
                        <img
                          src={derivativeFileUrl(photo.thumbnail_derivative_id)}
                          alt=""
                          loading="lazy"
                          className="h-full w-full object-cover transition-transform group-hover:scale-[1.03]"
                        />
                      ) : (
                        photo.processing_status === 'ready' && (
                          <ImageOff
                            className="h-8 w-8 text-gray-300 dark:text-gray-700"
                            strokeWidth={1.5}
                          />
                        )
                      )}
                      <PhotoProcessingOverlay
                        photo={photo}
                        hasImage={photo.thumbnail_derivative_id !== null}
                      />
                      {photo.is_missing && (
                        <span
                          className="absolute left-2 top-2 flex items-center gap-1 rounded-full bg-amber-500/90 px-2 py-0.5 text-[11px] font-medium text-white"
                          title="The original file is no longer in the library folder. The converted copy is kept."
                        >
                          <FileX className="h-3 w-3" strokeWidth={2.25} />
                          Original missing
                        </span>
                      )}
                    </div>
                    <div className="shrink-0 truncate px-3 py-3 text-xs text-gray-600 dark:text-gray-400">
                      {photo.relative_path.split('/').pop()}
                    </div>
                    {isSelecting && (
                      <div
                        className={`absolute right-2 top-2 h-5 w-5 rounded-full border-2 ${
                          isSelected
                            ? 'border-blue-500 bg-blue-500'
                            : 'border-white bg-white/60 dark:border-gray-300'
                        }`}
                      />
                    )}
                  </button>
                )
              })}
            </div>
          )
        })}
      </div>
    </div>
  )
}
