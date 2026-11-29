import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { GitMerge, UserRound } from 'lucide-react'
import { listPeople } from '../api/client'
import { PersonDetailModal } from '../components/PersonDetailModal'
import { PersonMergeModal } from '../components/PersonMergeModal'

export function PeoplePage() {
  const { personId } = useParams()
  const navigate = useNavigate()
  const { data: people, isLoading } = useQuery({ queryKey: ['people'], queryFn: listPeople })
  const [mergeOpen, setMergeOpen] = useState(false)

  return (
    <div className="h-full overflow-auto p-5">
      <div className="mb-5 flex items-center justify-between">
        <h1 className="text-lg font-semibold text-gray-900 dark:text-gray-100">People</h1>
        {people && people.length >= 2 && (
          <button
            type="button"
            onClick={() => setMergeOpen(true)}
            className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            <GitMerge className="h-4 w-4" strokeWidth={1.75} />
            Merge people
          </button>
        )}
      </div>

      {isLoading && <p className="text-sm text-gray-400">Loading…</p>}
      {!isLoading && (!people || people.length === 0) && (
        <p className="text-sm text-gray-400">No people tagged yet.</p>
      )}

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
        {(people ?? []).map((person) => (
          <button
            key={person.id}
            type="button"
            onClick={() => navigate(`/people/${person.id}`)}
            className="flex items-center gap-3 rounded-xl border border-gray-200 p-3.5 text-left text-sm transition-colors hover:border-blue-400 dark:border-gray-800 dark:hover:border-blue-500"
          >
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gray-100 text-gray-400 dark:bg-gray-800 dark:text-gray-500">
              <UserRound className="h-5 w-5" strokeWidth={1.75} />
            </span>
            <span className="min-w-0">
              <p className="truncate font-medium text-gray-900 dark:text-gray-100">{person.name}</p>
              {person.notes && (
                <p className="truncate text-xs text-gray-400">{person.notes}</p>
              )}
            </span>
          </button>
        ))}
      </div>

      {personId && (
        <PersonDetailModal personId={Number(personId)} onClose={() => navigate('/people')} />
      )}
      {mergeOpen && <PersonMergeModal onClose={() => setMergeOpen(false)} />}
    </div>
  )
}
