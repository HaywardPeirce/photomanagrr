import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, FileX, History, ImageOff, X } from 'lucide-react'
import { getPhoto, listPhotoDerivatives } from '../api/client'
import { isPhotoProcessing } from '../lib/photoProcessing'
import { photoVersions, versionLabel } from '../lib/photoVersions'
import { parseServerDate } from '../lib/serverDate'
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
  const [searchParams, setSearchParams] = useSearchParams()
  const tabParam = searchParams.get('tab')
  const tab: Tab = TABS.includes(tabParam as Tab) ? (tabParam as Tab) : 'info'

  const [facesDrawingEnabled, setFacesDrawingEnabled] = useState(false)
  const [pendingRegion, setPendingRegion] = useState<NormalizedRegion | null>(null)

  const { data: photo, isLoading } = useQuery({
    queryKey: ['photo', photoId],
    queryFn: () => getPhoto(photoId),
    refetchInterval: (query) => (query.state.data && isPhotoProcessing(query.state.data) ? 2000 : false),
  })

  // An earlier version picked on the History tab (?version=<id>), shown in
  // place of the current one. Only one of this photo's versions counts.
  const versionParam = Number(searchParams.get('version')) || null
  const { data: derivatives } = useQuery({
    queryKey: ['derivatives', photoId],
    queryFn: () => listPhotoDerivatives(photoId),
    enabled: versionParam !== null,
  })
  const viewedVersion =
    photoVersions(derivatives).find((d) => d.id === versionParam && !d.is_current_viewable) ??
    null

  // A stale or foreign version (e.g. after moving to the next photo, or once
  // it's been restored) is dropped from the URL.
  useEffect(() => {
    if (versionParam !== null && derivatives && !viewedVersion) {
      setSearchParams(
        (prev) => {
          const params = new URLSearchParams(prev)
          params.delete('version')
          return params
        },
        { replace: true },
      )
    }
  }, [versionParam, derivatives, viewedVersion, setSearchParams])

  function setTab(next: Tab) {
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev)
        params.set('tab', next)
        // Viewing an earlier version belongs to the History tab.
        params.delete('version')
        return params
      },
      { replace: true },
    )
  }

  function backToCurrent() {
    setSearchParams((prev) => {
      const params = new URLSearchParams(prev)
      params.delete('version')
      return params
    })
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

      {/* A size container, so the photo can be capped at the pane's height
          (100cqh) as well as its width. */}
      <div className="relative flex flex-1 items-center justify-center bg-black [container-type:size] md:basis-2/3">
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
            versionId={viewedVersion?.id}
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
        {viewedVersion && (
          <div className="absolute inset-x-0 top-0 z-40 flex flex-wrap items-center justify-center gap-x-3 gap-y-1.5 bg-amber-100/95 px-14 py-2 text-sm text-amber-900 backdrop-blur-sm dark:bg-amber-950/90 dark:text-amber-200">
            <History className="h-4 w-4 shrink-0" strokeWidth={2} />
            <span className="min-w-0">
              Viewing an earlier version: {versionLabel(viewedVersion)},{' '}
              {parseServerDate(viewedVersion.created_at).toLocaleString()}
            </span>
            <button
              type="button"
              onClick={backToCurrent}
              className="shrink-0 rounded-lg bg-amber-900/10 px-2.5 py-1 text-xs font-medium hover:bg-amber-900/20 dark:bg-amber-200/10 dark:hover:bg-amber-200/20"
            >
              Back to current
            </button>
          </div>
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
              {photo.processing_status === 'failed' && (
                <p className="mt-5 text-xs text-red-600 dark:text-red-400">
                  Converting this photo failed: {photo.processing_error ?? 'unknown error'}.{' '}
                  <button
                    type="button"
                    onClick={() => setTab('history')}
                    className="underline underline-offset-2"
                  >
                    Try again on the History tab
                  </button>
                </p>
              )}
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
          {photo && tab === 'history' && <PhotoHistoryTab photo={photo} />}
        </div>
      </div>
    </div>
  )
}
