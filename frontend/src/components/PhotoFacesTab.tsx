import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  addPersonToPhoto,
  clearPersonRegion,
  createPerson,
  listPeople,
  type Photo,
} from '../api/client'
import type { NormalizedRegion } from '../lib/faceRegion'

interface PhotoFacesTabProps {
  photo: Photo
  drawingEnabled: boolean
  onToggleDrawing: () => void
  pendingRegion: NormalizedRegion | null
  onPendingRegionConsumed: () => void
}

export function PhotoFacesTab({
  photo,
  drawingEnabled,
  onToggleDrawing,
  pendingRegion,
  onPendingRegionConsumed,
}: PhotoFacesTabProps) {
  const queryClient = useQueryClient()
  const photoId = photo.id
  const [assignQuery, setAssignQuery] = useState('')

  const { data: allPeople } = useQuery({ queryKey: ['people'], queryFn: listPeople })

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ['photo', photoId] })
    queryClient.invalidateQueries({ queryKey: ['photos'] })
    // Face boxes are where profile pictures come from.
    queryClient.invalidateQueries({ queryKey: ['people'] })
    queryClient.invalidateQueries({ queryKey: ['person'] })
  }

  const setRegionMutation = useMutation({
    mutationFn: (args: { personId: number; region: NormalizedRegion }) =>
      addPersonToPhoto(photoId, args.personId, args.region),
    onSuccess: () => {
      invalidate()
      onPendingRegionConsumed()
      setAssignQuery('')
    },
  })
  const clearRegionMutation = useMutation({
    mutationFn: (personId: number) => clearPersonRegion(photoId, personId),
    onSuccess: invalidate,
  })
  const createPersonMutation = useMutation({
    mutationFn: (name: string) => createPerson(name),
    onSuccess: async (person) => {
      await queryClient.invalidateQueries({ queryKey: ['people'] })
      if (pendingRegion) setRegionMutation.mutate({ personId: person.id, region: pendingRegion })
    },
  })

  const taggedPeople = photo.people ?? []
  const existingIds = new Set(taggedPeople.map((p) => p.id))
  const matches = assignQuery.trim()
    ? (allPeople ?? []).filter((p) => p.name.toLowerCase().includes(assignQuery.toLowerCase()))
    : []
  const exactMatchExists = (allPeople ?? []).some(
    (p) => p.name.toLowerCase() === assignQuery.trim().toLowerCase(),
  )

  return (
    <div className="space-y-5 text-sm">
      <div>
        <button
          type="button"
          onClick={onToggleDrawing}
          className={`w-full rounded-lg border px-3.5 py-2 text-sm font-medium ${
            drawingEnabled
              ? 'border-purple-400 bg-purple-50 text-purple-700 dark:bg-purple-950 dark:text-purple-300'
              : 'border-gray-300 hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800'
          }`}
        >
          {drawingEnabled ? 'Cancel drawing' : 'Draw a face box'}
        </button>
        {drawingEnabled && !pendingRegion && (
          <p className="mt-1.5 text-xs text-gray-400">
            Click and drag on the photo to draw a box around a face.
          </p>
        )}
      </div>

      {pendingRegion && (
        <div className="rounded-lg border border-dashed border-purple-400 p-3">
          <p className="mb-2 text-xs text-gray-500">Assign this box to:</p>
          <input
            type="text"
            autoFocus
            placeholder="Search or add a person…"
            value={assignQuery}
            onChange={(e) => setAssignQuery(e.target.value)}
            className="mb-2 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
          <div className="max-h-40 overflow-auto">
            {matches.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setRegionMutation.mutate({ personId: p.id, region: pendingRegion })}
                className="block w-full rounded px-3 py-2 text-left hover:bg-gray-100 dark:hover:bg-gray-800"
              >
                {p.name}
                {existingIds.has(p.id) ? ' (already tagged)' : ''}
              </button>
            ))}
            {assignQuery.trim() && !exactMatchExists && (
              <button
                type="button"
                onClick={() => createPersonMutation.mutate(assignQuery.trim())}
                className="block w-full rounded px-3 py-2 text-left text-blue-600 hover:bg-gray-100 dark:text-blue-400 dark:hover:bg-gray-800"
              >
                + Create "{assignQuery.trim()}"
              </button>
            )}
          </div>
        </div>
      )}

      <div>
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Tagged people
        </span>
        {taggedPeople.length === 0 && (
          <p className="text-xs text-gray-400">No one tagged yet -- add people from the Info tab.</p>
        )}
        <div className="space-y-1.5">
          {taggedPeople.map((p) => (
            <div
              key={p.id}
              className="flex items-center justify-between rounded-lg border border-gray-200 px-3 py-2 dark:border-gray-800"
            >
              <span className="font-medium text-gray-900 dark:text-gray-100">{p.name}</span>
              {p.region_x != null ? (
                <button
                  type="button"
                  onClick={() => clearRegionMutation.mutate(p.id)}
                  className="text-xs text-gray-400 hover:text-red-500"
                >
                  Clear box
                </button>
              ) : (
                <span className="text-xs text-gray-400">No box drawn</span>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
