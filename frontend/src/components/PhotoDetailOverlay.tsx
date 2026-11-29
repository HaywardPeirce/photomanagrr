import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, FileX, ImageOff, X } from 'lucide-react'
import { convertPhoto, getPhoto } from '../api/client'
import { useJobTrigger } from '../lib/useJobs'
import { JobButton } from './JobButton'
import { isPhotoProcessing } from '../lib/photoProcessing'
import { PhotoProcessingOverlay } from './PhotoProcessingState'
import { PhotoInfoTab } from './PhotoInfoTab'
import { PhotoEditTab } from './PhotoEditTab'
import { PhotoAlbumsTab } from './PhotoAlbumsTab'
import { PhotoHistoryTab } from './PhotoHistoryTab'
import { PhotoFaceCanvas } from './PhotoFaceCanvas'
import { PhotoFacesTab } from './PhotoFacesTab'
import type { NormalizedRegion } from '../lib/faceRegion'

interface PhotoDetailOverlayProps {
  photoId: number
  backHref: string
  onNavigateSibling: (direction: 'prev' | 'next') => void
}

const TABS = ['info', 'faces', 'edit', 'albums', 'history'] as const
type Tab = (typeof TABS)[number]

export function PhotoDetailOverlay({ photoId, backHref, onNavigateSibling }: PhotoDetailOverlayProps) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const tabParam = searchParams.get('tab')
  const tab: Tab = TABS.includes(tabParam as Tab) ? (tabParam as Tab) : 'info'

  const [convertFormat, setConvertFormat] = useState<'JPEG' | 'AVIF'>('JPEG')
  const [facesDrawingEnabled, setFacesDrawingEnabled] = useState(false)
  const [pendingRegion, setPendingRegion] = useState<NormalizedRegion | null>(null)

  const { data: photo, isLoading } = useQuery({
    queryKey: ['photo', photoId],
    queryFn: () => getPhoto(photoId),
    refetchInterval: (query) => (query.state.data && isPhotoProcessing(query.state.data) ? 2000 : false),
  })

  const convert = useJobTrigger({
    scope: { type: 'convert', targetType: 'photo', targetId: photoId },
    start: () => convertPhoto(photoId, { format: convertFormat }),
    onFinished: () => {
      queryClient.invalidateQueries({ queryKey: ['photo', photoId] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
    trackLastResult: false,
  })

  function setTab(next: Tab) {
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev)
        params.set('tab', next)
        return params
      },
      { replace: true },
    )
  }

  function close() {
    navigate(backHref)
  }

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') close()
      if (e.key === 'ArrowLeft') onNavigateSibling('prev')
      if (e.key === 'ArrowRight') onNavigateSibling('next')
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [backHref])

  // Drawing state is scoped to viewing one photo on the faces tab -- drop it
  // on navigating to a sibling photo or away from that tab, so a half-drawn
  // box never silently carries over to the wrong photo.
  useEffect(() => {
    setFacesDrawingEnabled(false)
    setPendingRegion(null)
  }, [photoId])
  useEffect(() => {
    if (tab !== 'faces') {
      setFacesDrawingEnabled(false)
      setPendingRegion(null)
    }
  }, [tab])

  return (
    <div
      className="fixed inset-0 z-40 flex flex-col bg-black/80 md:flex-row"
      role="dialog"
      aria-modal="true"
    >
      <button
        type="button"
        onClick={close}
        aria-label="Close"
        className="absolute right-3 top-3 z-50 rounded-full bg-black/50 p-2 text-white backdrop-blur-sm hover:bg-black/70"
      >
        <X className="h-5 w-5" strokeWidth={2} />
      </button>

      <div className="relative flex flex-1 items-center justify-center bg-black md:basis-2/3">
        {/* Inside the photo pane, so they flank the photo rather than the page. */}
        <button
          type="button"
          onClick={() => onNavigateSibling('prev')}
          className="absolute left-2 top-1/2 z-50 -translate-y-1/2 rounded-full bg-black/40 p-2 text-white backdrop-blur-sm hover:bg-black/60"
          aria-label="Previous photo"
        >
          <ChevronLeft className="h-5 w-5" strokeWidth={2} />
        </button>
        <button
          type="button"
          onClick={() => onNavigateSibling('next')}
          className="absolute right-2 top-1/2 z-50 -translate-y-1/2 rounded-full bg-black/40 p-2 text-white backdrop-blur-sm hover:bg-black/60"
          aria-label="Next photo"
        >
          <ChevronRight className="h-5 w-5" strokeWidth={2} />
        </button>
        {photo?.current_derivative_id ? (
          <PhotoFaceCanvas
            photo={photo}
            drawingEnabled={tab === 'faces' && facesDrawingEnabled}
            onRegionDrawn={(region) => {
              setPendingRegion(region)
              setFacesDrawingEnabled(false)
            }}
          />
        ) : (
          (!photo || photo.processing_status === 'ready') && (
            <ImageOff className="h-16 w-16 text-gray-600" strokeWidth={1.25} />
          )
        )}
        {photo && (
          <PhotoProcessingOverlay
            photo={photo}
            hasImage={photo.current_derivative_id !== null}
            size="detail"
          />
        )}
      </div>

      <div className="flex h-1/2 flex-col overflow-hidden bg-white md:h-full md:basis-1/3 dark:bg-gray-950">
        <div className="flex shrink-0 border-b border-gray-200 pr-12 dark:border-gray-800">
          {TABS.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`flex-1 py-3.5 text-sm font-medium capitalize transition-colors ${
                tab === t
                  ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                  : 'text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200'
              }`}
            >
              {t}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-auto p-5">
          {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
          {photo && tab === 'info' && (
            <>
              {photo.is_missing && (
                <p className="mb-5 flex gap-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                  <FileX className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={2} />
                  The original file is no longer in the library folder. Its converted copy, tags and
                  albums are kept; converting again needs the original back.
                </p>
              )}
              <PhotoInfoTab photo={photo} />

              <div className="mt-5 border-t border-gray-200 pt-5 dark:border-gray-800">
                <p className="mb-2.5 text-xs font-medium uppercase tracking-wide text-gray-500">
                  Viewable version
                </p>
                {photo.current_derivative_id ? (
                  <p className="mb-2.5 text-xs text-gray-400">A converted viewable version exists.</p>
                ) : (
                  <p className="mb-2.5 text-xs text-gray-400">
                    No converted viewable version yet -- convert this archival file for browsing/Plex.
                  </p>
                )}
                {photo.processing_status === 'failed' && (
                  <p className="mb-2.5 text-xs text-red-600 dark:text-red-400">
                    Last conversion failed: {photo.processing_error ?? 'unknown error'}
                  </p>
                )}
                <div className="flex items-center gap-2">
                  <select
                    value={convertFormat}
                    onChange={(e) => setConvertFormat(e.target.value as 'JPEG' | 'AVIF')}
                    className="rounded-lg border border-gray-300 px-2.5 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
                  >
                    <option value="JPEG">JPEG</option>
                    <option value="AVIF">AVIF</option>
                  </select>
                  <JobButton
                    trigger={convert}
                    idleLabel={
                      photo.processing_status === 'failed'
                        ? 'Retry convert'
                        : photo.current_derivative_id
                          ? 'Re-convert'
                          : 'Convert'
                    }
                    activeLabel="Converting"
                    // Already being converted by the import job, or nothing to convert from.
                    disabled={isPhotoProcessing(photo) || photo.is_missing}
                    className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700"
                  />
                </div>
              </div>
            </>
          )}
          {photo && tab === 'faces' && (
            <PhotoFacesTab
              photo={photo}
              drawingEnabled={facesDrawingEnabled}
              onToggleDrawing={() => {
                setFacesDrawingEnabled((enabled) => !enabled)
                setPendingRegion(null)
              }}
              pendingRegion={pendingRegion}
              onPendingRegionConsumed={() => setPendingRegion(null)}
            />
          )}
          {photo && tab === 'edit' && <PhotoEditTab photo={photo} />}
          {photo && tab === 'albums' && <PhotoAlbumsTab photoId={photo.id} />}
          {photo && tab === 'history' && <PhotoHistoryTab photoId={photo.id} />}
        </div>
      </div>
    </div>
  )
}
