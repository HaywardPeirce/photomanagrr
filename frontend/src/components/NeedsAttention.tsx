import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ImageOff, RotateCcw } from 'lucide-react'
import { bulkConvertPhotos, derivativeFileUrl, listNeedsAttention } from '../api/client'
import { parseServerDate } from '../lib/serverDate'

/** Photos that failed somewhere in the import pipeline, each with its
 *  plain-language hint and a retry. Retrying is an ordinary convert. */
export function NeedsAttention() {
  const queryClient = useQueryClient()
  const { data: items } = useQuery({
    queryKey: ['needs-attention'],
    queryFn: listNeedsAttention,
    refetchInterval: 10000,
  })
  const retry = useMutation({
    mutationFn: (photoIds: number[]) => bulkConvertPhotos(photoIds),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['needs-attention'] })
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
      queryClient.invalidateQueries({ queryKey: ['photos'] })
    },
  })

  if (!items || items.length === 0) return null

  return (
    <section className="mb-8">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold text-gray-900 dark:text-gray-100">
          <AlertTriangle className="h-4 w-4 text-amber-500" strokeWidth={2} />
          Needs attention ({items.length})
        </h2>
        {items.length > 1 && (
          <button
            type="button"
            disabled={retry.isPending}
            onClick={() => retry.mutate(items.map((item) => item.photo_id))}
            className="inline-flex items-center gap-2 rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-60 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            <RotateCcw className="h-4 w-4" strokeWidth={2} />
            Retry all
          </button>
        )}
      </div>
      <ul className="overflow-hidden rounded-xl border border-amber-200 dark:border-amber-900">
        {items.map((item) => (
          <li
            key={item.photo_id}
            className="flex items-center gap-3 border-b border-amber-100 p-3 last:border-b-0 dark:border-amber-950"
          >
            <Link to={`/library/${item.photo_id}`} className="shrink-0">
              {item.thumbnail_derivative_id ? (
                <img
                  src={derivativeFileUrl(item.thumbnail_derivative_id)}
                  alt=""
                  className="h-12 w-12 rounded-lg object-cover"
                />
              ) : (
                <span className="flex h-12 w-12 items-center justify-center rounded-lg bg-gray-100 dark:bg-gray-800">
                  <ImageOff className="h-5 w-5 text-gray-400" strokeWidth={1.75} />
                </span>
              )}
            </Link>
            <div className="min-w-0 flex-1">
              <Link
                to={`/library/${item.photo_id}`}
                className="block truncate text-sm font-medium text-gray-900 hover:underline dark:text-gray-100"
              >
                {item.relative_path}
              </Link>
              <p className="text-sm text-red-600 dark:text-red-400">{item.error}</p>
              <p className="text-xs text-gray-500">
                {item.library_root} · failed at {item.stage ?? 'unknown stage'}
                {item.updated_at && ` · ${parseServerDate(item.updated_at).toLocaleString()}`} ·{' '}
                <Link
                  to={`/settings/logs?entityType=photo&entityId=${item.photo_id}`}
                  className="text-blue-600 hover:underline dark:text-blue-400"
                >
                  activity
                </Link>
              </p>
            </div>
            <button
              type="button"
              disabled={retry.isPending}
              onClick={() => retry.mutate([item.photo_id])}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium hover:bg-gray-50 disabled:opacity-60 dark:border-gray-700 dark:hover:bg-gray-800"
            >
              <RotateCcw className="h-3.5 w-3.5" strokeWidth={2} />
              Retry
            </button>
          </li>
        ))}
      </ul>
      {retry.error && (
        <p className="mt-2 text-sm text-red-600 dark:text-red-400">
          Couldn't retry: {retry.error.message}
        </p>
      )}
    </section>
  )
}
