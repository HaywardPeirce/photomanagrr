import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { RotateCcw } from 'lucide-react'
import { derivativeFileUrl, editPhoto } from '../api/client'
import { useJobTrigger } from '../lib/useJobs'
import { EntityActivity } from './ActivityList'
import { parseServerDate } from '../lib/serverDate'

interface DerivativeRecord {
  id: number
  kind: string
  ops_json: string | null
  is_current_viewable: boolean
  created_at: string
}

async function listDerivatives(photoId: number): Promise<DerivativeRecord[]> {
  const res = await fetch(`/api/photos/${photoId}/derivatives`)
  if (!res.ok) throw new Error('Failed to load history')
  return res.json()
}

function summarizeOps(opsJson: string | null): string {
  if (!opsJson) return ''
  try {
    const ops = JSON.parse(opsJson) as { op: string }[]
    return ops.map((o) => o.op).join(', ')
  } catch {
    return ''
  }
}

// Thumbnail/preview derivatives are always regenerated from whichever
// derivative here is current -- they're a side effect, not a distinct
// version, so History only tracks the view-optimized lineage: the original
// archival->viewable conversion and every edit rendered from it.
const HISTORY_KINDS = new Set(['viewable_conversion', 'edit_render'])

interface PhotoHistoryTabProps {
  photoId: number
}

export function PhotoHistoryTab({ photoId }: PhotoHistoryTabProps) {
  const queryClient = useQueryClient()
  // Which row's Restore was clicked: state for the row's label, plus a ref
  // so start() can read it in the same click handler.
  const [restoringId, setRestoringId] = useState<number | null>(null)
  const restoreTargetRef = useRef<number | null>(null)

  const { data: allDerivatives, isLoading } = useQuery({
    queryKey: ['derivatives', photoId],
    queryFn: () => listDerivatives(photoId),
  })

  // Restoring is an edit render from an older derivative, so it shares the
  // edit_render scope with the Edit tab's Apply.
  const restore = useJobTrigger({
    scope: { type: 'edit_render', targetType: 'photo', targetId: photoId },
    start: () => editPhoto(photoId, restoreTargetRef.current, []),
    onFinished: () => {
      setRestoringId(null)
      queryClient.invalidateQueries({ queryKey: ['photo', photoId] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      queryClient.invalidateQueries({ queryKey: ['derivatives', photoId] })
    },
    trackLastResult: false,
  })

  useEffect(() => {
    if (restore.startError) setRestoringId(null)
  }, [restore.startError])

  function startRestore(derivativeId: number) {
    restoreTargetRef.current = derivativeId
    setRestoringId(derivativeId)
    restore.start()
  }

  if (isLoading) return <p className="text-sm text-gray-400">Loading…</p>

  const derivatives = (allDerivatives ?? []).filter((d) => HISTORY_KINDS.has(d.kind))

  const isRestoring = restore.isActive

  return (
    <div className="space-y-6">
      <div>
        <span className="mb-2.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Versions
        </span>
        {derivatives.length === 0 ? (
          <p className="text-sm text-gray-400">
            No derivatives yet — convert or edit this photo to see its history here.
          </p>
        ) : (
          <div className="space-y-2.5">
            {derivatives.map((d) => (
              <div
                key={d.id}
                className={`flex items-center gap-3 rounded-xl border p-2.5 ${
                  d.is_current_viewable
                    ? 'border-blue-400'
                    : 'border-gray-200 dark:border-gray-800'
                }`}
              >
                <img src={derivativeFileUrl(d.id)} alt="" className="h-12 w-12 rounded-lg object-cover" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium capitalize text-gray-900 dark:text-gray-100">
                    {d.kind.replace('_', ' ')}
                    {d.is_current_viewable && (
                      <span className="ml-1 text-blue-600 dark:text-blue-400">(current)</span>
                    )}
                  </p>
                  <p className="truncate text-xs text-gray-500">{summarizeOps(d.ops_json) || '—'}</p>
                  <p className="text-xs text-gray-400">{parseServerDate(d.created_at).toLocaleString()}</p>
                </div>
                {!d.is_current_viewable && (
                  <button
                    type="button"
                    disabled={isRestoring}
                    onClick={() => startRestore(d.id)}
                    className="flex shrink-0 items-center gap-1.5 rounded-lg border border-gray-300 px-2.5 py-1.5 text-xs font-medium hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:hover:bg-gray-800"
                  >
                    <RotateCcw className="h-3 w-3" strokeWidth={2} />
                    {restoringId === d.id ? 'Restoring…' : 'Restore'}
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
      <EntityActivity entityType="photo" entityId={photoId} />
    </div>
  )
}
