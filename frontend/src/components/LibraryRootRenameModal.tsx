import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { renameLibraryRoot, type LibraryRoot } from '../api/client'

/** Rename a library root. The name is kept in the app, so it outlasts
 *  restarts; clearing it goes back to the name from .env. */
export function LibraryRootRenameModal({ root, onClose }: { root: LibraryRoot; onClose: () => void }) {
  const queryClient = useQueryClient()
  const [name, setName] = useState(root.label)

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [onClose])

  const save = useMutation({
    mutationFn: (label: string | null) => renameLibraryRoot(root.id, label),
    onSuccess: () => {
      // Root names show in Folder albums settings and album details too.
      queryClient.invalidateQueries({ queryKey: ['library-roots'] })
      queryClient.invalidateQueries({ queryKey: ['folder-album-rules'] })
      queryClient.invalidateQueries({ queryKey: ['album'] })
      onClose()
    },
  })

  const trimmed = name.trim()
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      onClick={onClose}
    >
      <form
        className="w-full max-w-md rounded-xl bg-white shadow-xl dark:bg-gray-900"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault()
          if (trimmed) save.mutate(trimmed)
        }}
      >
        <div className="flex items-center justify-between border-b border-gray-200 px-5 py-4 dark:border-gray-800">
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100">
            Rename library root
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
        <div className="space-y-3 p-5 text-sm">
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
              Name
            </span>
            <input
              type="text"
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              onFocus={(e) => e.currentTarget.select()}
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
            />
          </label>
          <p className="text-xs text-gray-400">
            Shown throughout photomanagrr. The folder itself isn't renamed. The name from .env is
            &ldquo;{root.configured_label}&rdquo;.
          </p>
          {save.error && (
            <p className="text-sm text-red-600 dark:text-red-400">
              Couldn't rename: {save.error.message}
            </p>
          )}
        </div>
        <div className="flex items-center justify-between gap-2 border-t border-gray-200 px-5 py-3 dark:border-gray-800">
          {root.custom_label !== null ? (
            <button
              type="button"
              disabled={save.isPending}
              onClick={() => save.mutate(null)}
              className="text-sm font-medium text-blue-600 hover:underline disabled:opacity-50 dark:text-blue-400"
            >
              Use the name from .env
            </button>
          ) : (
            <span />
          )}
          <button
            type="submit"
            disabled={!trimmed || trimmed === root.label || save.isPending}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {save.isPending ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </div>
  )
}
