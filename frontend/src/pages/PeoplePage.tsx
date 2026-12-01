import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { GitMerge, LayoutGrid, Share2 } from 'lucide-react'
import { getPeopleGraph, listPeople } from '../api/client'
import { PeopleGraph } from '../components/PeopleGraph'
import { PersonAvatar } from '../components/PersonAvatar'
import { PersonDetailModal } from '../components/PersonDetailModal'
import { PersonMergeModal } from '../components/PersonMergeModal'

/** /people is the grid; /people?view=graph shows who appears with whom. The
 *  view stays in the URL while a person's window is open over it. */
export function PeoplePage() {
  const { personId } = useParams()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const view = searchParams.get('view') === 'graph' ? 'graph' : 'grid'
  const viewQuery = view === 'graph' ? '?view=graph' : ''
  const { data: people, isLoading } = useQuery({ queryKey: ['people'], queryFn: listPeople })
  const { data: graph } = useQuery({
    queryKey: ['people', 'graph'],
    queryFn: getPeopleGraph,
    enabled: view === 'graph',
  })
  const [mergeOpen, setMergeOpen] = useState(false)

  const tab = (active: boolean) =>
    `flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium ${
      active
        ? 'bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300'
        : 'text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800'
    }`

  return (
    <div className="flex h-full flex-col p-5">
      <div className="mb-5 flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1">
          <h1 className="mr-3 text-lg font-semibold text-gray-900 dark:text-gray-100">People</h1>
          <Link to="/people" className={tab(view === 'grid')}>
            <LayoutGrid className="h-4 w-4" strokeWidth={1.75} />
            Grid
          </Link>
          <Link to="/people?view=graph" className={tab(view === 'graph')}>
            <Share2 className="h-4 w-4" strokeWidth={1.75} />
            Graph
          </Link>
        </div>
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

      {view === 'grid' && (
        <div className="min-h-0 flex-1 overflow-auto">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
            {(people ?? []).map((person) => (
              <button
                key={person.id}
                type="button"
                onClick={() => navigate(`/people/${person.id}`)}
                className="flex items-center gap-3 rounded-xl border border-gray-200 p-3.5 text-left text-sm transition-colors hover:border-blue-400 dark:border-gray-800 dark:hover:border-blue-500"
              >
                <PersonAvatar url={person.profile_picture_url} />
                <span className="min-w-0">
                  <p className="truncate font-medium text-gray-900 dark:text-gray-100">
                    {person.name}
                  </p>
                  {person.notes && (
                    <p className="truncate text-xs text-gray-400">{person.notes}</p>
                  )}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {view === 'graph' && graph && graph.people.length > 0 && (
        <div className="flex min-h-0 flex-1 flex-col">
          <p className="mb-2 shrink-0 text-xs text-gray-400">
            {graph.links.length === 0
              ? 'No two people are tagged in the same photo yet.'
              : 'A line joins two people who appear in photos together; the number is how many. Click a line to see those photos, or a person to open them. Drag people to rearrange.'}
          </p>
          <div className="min-h-0 flex-1 overflow-hidden rounded-xl border border-gray-200 dark:border-gray-800">
            <PeopleGraph data={graph} />
          </div>
        </div>
      )}

      {personId && (
        <PersonDetailModal
          personId={Number(personId)}
          onClose={() => navigate(`/people${viewQuery}`)}
        />
      )}
      {mergeOpen && <PersonMergeModal onClose={() => setMergeOpen(false)} />}
    </div>
  )
}
