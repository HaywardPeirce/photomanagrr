import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { bulkTagPhotos, listPeople } from '../api/client'

interface BulkTagModalProps {
  photoIds: number[]
  onClose: () => void
}

export function BulkTagModal({ photoIds, onClose }: BulkTagModalProps) {
  const queryClient = useQueryClient()
  const { data: people } = useQuery({ queryKey: ['people'], queryFn: listPeople })

  const [tagsInput, setTagsInput] = useState('')
  const [selectedPeople, setSelectedPeople] = useState<Set<number>>(new Set())
  const [city, setCity] = useState('')
  const [country, setCountry] = useState('')

  const mutation = useMutation({
    mutationFn: () =>
      bulkTagPhotos(photoIds, {
        add_tags: tagsInput
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean),
        add_people: Array.from(selectedPeople),
        location_city: city || undefined,
        location_country: country || undefined,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['photos'] })
      onClose()
    },
  })

  function togglePerson(id: number) {
    setSelectedPeople((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl dark:bg-gray-900">
        <h2 className="mb-4 text-base font-semibold text-gray-900 dark:text-gray-100">
          Apply to {photoIds.length} photo(s)
        </h2>

        <label className="mb-4 block text-sm">
          <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
            Add tags (comma-separated)
          </span>
          <input
            type="text"
            value={tagsInput}
            onChange={(e) => setTagsInput(e.target.value)}
            placeholder="vacation, family"
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
          />
        </label>

        {people && people.length > 0 && (
          <div className="mb-4">
            <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
              Add people
            </span>
            <div className="max-h-32 space-y-0.5 overflow-auto rounded-lg border border-gray-200 p-2 dark:border-gray-700">
              {people.map((person) => (
                <label key={person.id} className="flex items-center gap-2 px-1 py-0.5 text-sm">
                  <input
                    type="checkbox"
                    checked={selectedPeople.has(person.id)}
                    onChange={() => togglePerson(person.id)}
                  />
                  {person.name}
                </label>
              ))}
            </div>
          </div>
        )}

        <div className="mb-5 grid grid-cols-2 gap-3">
          <label className="text-sm">
            <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
              City
            </span>
            <input
              type="text"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
            />
          </label>
          <label className="text-sm">
            <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
              Country
            </span>
            <input
              type="text"
              value={country}
              onChange={(e) => setCountry(e.target.value)}
              className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-800"
            />
          </label>
        </div>

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate()}
            className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {mutation.isPending ? 'Applying…' : 'Apply'}
          </button>
        </div>
      </div>
    </div>
  )
}
