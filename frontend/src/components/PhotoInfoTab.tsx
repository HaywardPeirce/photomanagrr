import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import {
  addPersonToPhoto,
  addTagToPhoto,
  createPerson,
  listPeople,
  removePersonFromPhoto,
  removeTagFromPhoto,
  updatePhoto,
  type Photo,
} from '../api/client'

interface PhotoInfoTabProps {
  photo: Photo
}

function toLocalDateTimeInputValue(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function PhotoInfoTab({ photo }: PhotoInfoTabProps) {
  const queryClient = useQueryClient()
  const photoId = photo.id

  const [city, setCity] = useState(photo.location_city ?? '')
  const [country, setCountry] = useState(photo.location_country ?? '')
  const [notes, setNotes] = useState(photo.notes ?? '')
  const [captureDate, setCaptureDate] = useState(toLocalDateTimeInputValue(photo.capture_date))
  const [newTag, setNewTag] = useState('')
  const [personQuery, setPersonQuery] = useState('')
  const [personDropdownOpen, setPersonDropdownOpen] = useState(false)
  const [showExif, setShowExif] = useState(false)

  const exifEntries = useMemo(() => {
    if (!photo.exif_json) return null
    try {
      const parsed = JSON.parse(photo.exif_json) as Record<string, unknown>
      return Object.entries(parsed).sort(([a], [b]) => a.localeCompare(b))
    } catch {
      return null
    }
  }, [photo.exif_json])

  // Reset local edit state when the underlying photo changes (e.g. next/prev nav).
  useEffect(() => {
    setCity(photo.location_city ?? '')
    setCountry(photo.location_country ?? '')
    setNotes(photo.notes ?? '')
    setCaptureDate(toLocalDateTimeInputValue(photo.capture_date))
  }, [photo.id, photo.location_city, photo.location_country, photo.notes, photo.capture_date])

  const { data: allPeople } = useQuery({ queryKey: ['people'], queryFn: listPeople })

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ['photo', photoId] })
    queryClient.invalidateQueries({ queryKey: ['photos'] })
  }

  const updateMutation = useMutation({
    mutationFn: (update: Parameters<typeof updatePhoto>[1]) => updatePhoto(photoId, update),
    onSuccess: invalidate,
  })
  const addTagMutation = useMutation({
    mutationFn: (name: string) => addTagToPhoto(photoId, name),
    onSuccess: invalidate,
  })
  const removeTagMutation = useMutation({
    mutationFn: (name: string) => removeTagFromPhoto(photoId, name),
    onSuccess: invalidate,
  })
  const addPersonMutation = useMutation({
    mutationFn: (personId: number) => addPersonToPhoto(photoId, personId),
    onSuccess: invalidate,
  })
  const removePersonMutation = useMutation({
    mutationFn: (personId: number) => removePersonFromPhoto(photoId, personId),
    onSuccess: () => {
      invalidate()
      // Untagging drops their face box, which may be their profile picture.
      queryClient.invalidateQueries({ queryKey: ['people'] })
      queryClient.invalidateQueries({ queryKey: ['person'] })
    },
  })
  const createPersonMutation = useMutation({
    mutationFn: (name: string) => createPerson(name),
    onSuccess: async (person) => {
      await queryClient.invalidateQueries({ queryKey: ['people'] })
      addPersonMutation.mutate(person.id)
      setPersonQuery('')
      setPersonDropdownOpen(false)
    },
  })

  function submitTag() {
    const name = newTag.trim()
    if (!name) return
    addTagMutation.mutate(name)
    setNewTag('')
  }

  function saveCaptureDate() {
    if (!captureDate) return
    updateMutation.mutate({ capture_date: new Date(captureDate).toISOString() })
  }

  const existingPeopleIds = new Set((photo.people ?? []).map((p) => p.id))
  const personMatches = personQuery.trim()
    ? (allPeople ?? []).filter(
        (p) => !existingPeopleIds.has(p.id) && p.name.toLowerCase().includes(personQuery.toLowerCase()),
      )
    : []
  const exactMatchExists = (allPeople ?? []).some(
    (p) => p.name.toLowerCase() === personQuery.trim().toLowerCase(),
  )

  return (
    <div className="space-y-6 text-sm">
      <dl className="space-y-3">
        <div>
          <dt className="text-gray-500">Path</dt>
          <dd className="break-all font-medium text-gray-900 dark:text-gray-100">{photo.relative_path}</dd>
        </div>
        <div>
          <dt className="text-gray-500">Format</dt>
          <dd className="font-medium text-gray-900 dark:text-gray-100">{photo.format}</dd>
        </div>
        <div>
          <dt className="text-gray-500">Dimensions</dt>
          <dd className="font-medium text-gray-900 dark:text-gray-100">
            {photo.width && photo.height ? `${photo.width} × ${photo.height}` : 'Unknown'}
          </dd>
        </div>
        <div>
          <dt className="text-gray-500">Size</dt>
          <dd className="font-medium text-gray-900 dark:text-gray-100">
            {(photo.size_bytes / 1024 / 1024).toFixed(1)} MB
          </dd>
        </div>
      </dl>

      <div className="border-t border-gray-200 pt-5 dark:border-gray-800">
        <label className="block">
          <span className="mb-1.5 flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-gray-500">
            Date &amp; time
            {photo.capture_date_source !== 'exif' && (
              <span className="normal-case tracking-normal text-gray-400">
                ({photo.capture_date_source})
              </span>
            )}
          </span>
          <input
            type="datetime-local"
            value={captureDate}
            onChange={(e) => setCaptureDate(e.target.value)}
            onBlur={saveCaptureDate}
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
        </label>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
            City
          </span>
          <input
            type="text"
            value={city}
            onChange={(e) => setCity(e.target.value)}
            onBlur={() => updateMutation.mutate({ location_city: city || null })}
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
            Country
          </span>
          <input
            type="text"
            value={country}
            onChange={(e) => setCountry(e.target.value)}
            onBlur={() => updateMutation.mutate({ location_country: country || null })}
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
        </label>
      </div>

      <div>
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          People
        </span>
        <div className="mb-2 flex flex-wrap gap-1.5">
          {(photo.people ?? []).map((person) => (
            <span
              key={person.id}
              className="flex items-center gap-1 rounded-full bg-purple-50 py-1 pl-3 pr-1.5 text-xs font-medium text-purple-700 dark:bg-purple-950 dark:text-purple-300"
            >
              {person.name}
              <button
                type="button"
                onClick={() => removePersonMutation.mutate(person.id)}
                aria-label={`Remove ${person.name}`}
                className="rounded-full p-0.5 hover:bg-purple-100 dark:hover:bg-purple-900"
              >
                <X className="h-3 w-3" strokeWidth={2.5} />
              </button>
            </span>
          ))}
        </div>
        <div className="relative">
          <input
            type="text"
            placeholder="Add a person…"
            value={personQuery}
            onChange={(e) => {
              setPersonQuery(e.target.value)
              setPersonDropdownOpen(true)
            }}
            onFocus={() => setPersonDropdownOpen(true)}
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
          {personDropdownOpen && personQuery.trim() && (
            <div className="absolute z-10 mt-1 w-full rounded-lg border border-gray-200 bg-white shadow-lg dark:border-gray-700 dark:bg-gray-900">
              {personMatches.map((person) => (
                <button
                  key={person.id}
                  type="button"
                  onClick={() => {
                    addPersonMutation.mutate(person.id)
                    setPersonQuery('')
                    setPersonDropdownOpen(false)
                  }}
                  className="block w-full px-3 py-2 text-left text-sm hover:bg-gray-100 dark:hover:bg-gray-800"
                >
                  {person.name}
                </button>
              ))}
              {!exactMatchExists && (
                <button
                  type="button"
                  onClick={() => createPersonMutation.mutate(personQuery.trim())}
                  className="block w-full px-3 py-2 text-left text-sm text-blue-600 hover:bg-gray-100 dark:text-blue-400 dark:hover:bg-gray-800"
                >
                  + Create "{personQuery.trim()}"
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      <div>
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Tags
        </span>
        <div className="mb-2 flex flex-wrap gap-1.5">
          {(photo.tags ?? []).map((t) => (
            <span
              key={t.id}
              className="flex items-center gap-1 rounded-full bg-blue-50 py-1 pl-3 pr-1.5 text-xs font-medium text-blue-700 dark:bg-blue-950 dark:text-blue-300"
            >
              {t.name}
              <button
                type="button"
                onClick={() => removeTagMutation.mutate(t.name)}
                aria-label={`Remove ${t.name}`}
                className="rounded-full p-0.5 hover:bg-blue-100 dark:hover:bg-blue-900"
              >
                <X className="h-3 w-3" strokeWidth={2.5} />
              </button>
            </span>
          ))}
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            placeholder="Add a tag…"
            value={newTag}
            onChange={(e) => setNewTag(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                submitTag()
              }
            }}
            className="flex-1 rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          />
          <button
            type="button"
            onClick={submitTag}
            className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            Add
          </button>
        </div>
      </div>

      <label className="block">
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Notes
        </span>
        <textarea
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          onBlur={() => updateMutation.mutate({ notes: notes || null })}
          rows={3}
          className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
        />
      </label>

      <div className="border-t border-gray-200 pt-5 dark:border-gray-800">
        <button
          type="button"
          onClick={() => setShowExif(true)}
          disabled={!exifEntries}
          className="flex w-full items-center justify-between text-xs font-medium uppercase tracking-wide text-gray-500 disabled:opacity-50"
        >
          <span>Raw EXIF data{exifEntries ? ` (${exifEntries.length})` : ''}</span>
          {exifEntries && <span className="normal-case text-blue-600 dark:text-blue-400">View</span>}
        </button>
        {!exifEntries && <p className="mt-1 text-xs text-gray-400">No EXIF data recorded for this file.</p>}
      </div>

      {showExif && exifEntries && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => setShowExif(false)}
        >
          <div
            className="flex max-h-[80vh] w-full max-w-lg flex-col rounded-xl bg-white shadow-xl dark:bg-gray-900"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-gray-200 px-5 py-4 dark:border-gray-800">
              <h2 className="text-sm font-semibold text-gray-900 dark:text-gray-100">
                Raw EXIF data ({exifEntries.length})
              </h2>
              <button
                type="button"
                onClick={() => setShowExif(false)}
                className="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800"
                aria-label="Close"
              >
                <X className="h-4 w-4" strokeWidth={2} />
              </button>
            </div>
            <div className="overflow-auto">
              <table className="w-full text-xs">
                <tbody>
                  {exifEntries.map(([key, value]) => (
                    <tr key={key} className="border-b border-gray-100 last:border-0 dark:border-gray-800">
                      <td className="whitespace-nowrap px-5 py-2 align-top font-medium text-gray-500">
                        {key}
                      </td>
                      <td className="break-all px-5 py-2 font-mono text-gray-900 dark:text-gray-100">
                        {typeof value === 'string' ? value : JSON.stringify(value)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
