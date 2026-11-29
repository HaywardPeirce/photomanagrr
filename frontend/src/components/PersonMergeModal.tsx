import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { listPeople, mergePerson } from '../api/client'

interface PersonMergeModalProps {
  onClose: () => void
}

export function PersonMergeModal({ onClose }: PersonMergeModalProps) {
  const queryClient = useQueryClient()
  const { data: people, isLoading } = useQuery({ queryKey: ['people'], queryFn: listPeople })
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [targetId, setTargetId] = useState<number | null>(null)

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [onClose])

  function toggle(id: number) {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
        if (targetId === id) setTargetId(null)
      } else {
        next.add(id)
      }
      return next
    })
  }

  // Every non-target selected person is merged into the target, one request
  // at a time -- sequential rather than Promise.all so a failure partway
  // through leaves a predictable, easy-to-explain partial result.
  const mergeMutation = useMutation({
    mutationFn: async () => {
      if (targetId === null) return
      for (const sourceId of selected) {
        if (sourceId !== targetId) await mergePerson(sourceId, targetId)
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['people'] })
      onClose()
    },
  })

  const selectedPeople = (people ?? []).filter((p) => selected.has(p.id))
  const targetName = (people ?? []).find((p) => p.id === targetId)?.name

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      onClick={onClose}
    >
      <div
        className="flex h-[80vh] w-full max-w-md flex-col rounded-xl bg-white shadow-xl dark:bg-gray-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between border-b border-gray-200 px-5 py-4 dark:border-gray-800">
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">
            Merge people
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
            aria-label="Close"
          >
            <X className="h-4 w-4" strokeWidth={2} />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-auto p-3">
          {isLoading && <p className="p-2 text-sm text-gray-400">Loading…</p>}
          {!isLoading && (people ?? []).length < 2 && (
            <p className="p-2 text-sm text-gray-400">Need at least two people to merge.</p>
          )}
          <div className="space-y-0.5">
            {(people ?? []).map((person) => (
              <label
                key={person.id}
                className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm hover:bg-gray-50 dark:hover:bg-gray-800"
              >
                <input
                  type="checkbox"
                  checked={selected.has(person.id)}
                  onChange={() => toggle(person.id)}
                />
                {person.name}
              </label>
            ))}
          </div>
        </div>

        {selected.size >= 2 && (
          <div className="shrink-0 border-t border-gray-200 p-4 dark:border-gray-800">
            <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">
              Merge into…
            </p>
            <div className="flex flex-wrap gap-1.5">
              {selectedPeople.map((person) => (
                <button
                  key={person.id}
                  type="button"
                  onClick={() => setTargetId(person.id)}
                  className={`rounded-full px-3 py-1 text-xs font-medium ${
                    targetId === person.id
                      ? 'bg-blue-600 text-white'
                      : 'bg-gray-100 text-gray-700 hover:bg-gray-200 dark:bg-gray-800 dark:text-gray-300 dark:hover:bg-gray-700'
                  }`}
                >
                  {person.name}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="flex shrink-0 items-center justify-between border-t border-gray-200 px-5 py-4 dark:border-gray-800">
          <span className="text-xs text-gray-500">
            {selected.size} selected{targetName && ` · merging into ${targetName}`}
          </span>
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
              disabled={selected.size < 2 || targetId === null || mergeMutation.isPending}
              onClick={() => mergeMutation.mutate()}
              className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {mergeMutation.isPending ? 'Merging…' : 'Merge'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
