import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getPlexSettings,
  listPlexSections,
  testPlexConnection,
  triggerPlexRefresh,
  updatePlexSettings,
  type PlexTestResult,
} from '../api/client'

export function PlexSettings() {
  const queryClient = useQueryClient()
  const { data: settings, isLoading } = useQuery({
    queryKey: ['plex-settings'],
    queryFn: getPlexSettings,
  })

  const [baseUrl, setBaseUrl] = useState('')
  const [token, setToken] = useState('')
  const [sectionId, setSectionId] = useState('')
  const [autoRefresh, setAutoRefresh] = useState(false)
  const [testResult, setTestResult] = useState<PlexTestResult | null>(null)

  useEffect(() => {
    if (!settings) return
    setBaseUrl(settings.plex_base_url ?? '')
    setSectionId(settings.plex_section_id ?? '')
    setAutoRefresh(settings.plex_auto_refresh)
  }, [settings])

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ['plex-settings'] })
  }

  const saveMutation = useMutation({
    mutationFn: () =>
      updatePlexSettings({
        plex_base_url: baseUrl,
        ...(token ? { plex_token: token } : {}),
      }),
    onSuccess: () => {
      setToken('')
      invalidate()
    },
  })

  const testMutation = useMutation({
    mutationFn: testPlexConnection,
    onSuccess: (result) => setTestResult(result),
  })

  const {
    data: sections,
    error: sectionsError,
    refetch: loadSections,
    isFetching: loadingSections,
  } = useQuery({
    queryKey: ['plex-sections'],
    queryFn: listPlexSections,
    enabled: false,
  })

  const saveSectionMutation = useMutation({
    mutationFn: (value: string) => updatePlexSettings({ plex_section_id: value }),
    onSuccess: invalidate,
  })

  const autoRefreshMutation = useMutation({
    mutationFn: (value: boolean) => updatePlexSettings({ plex_auto_refresh: value }),
    onSuccess: invalidate,
  })

  const manualRefreshMutation = useMutation({
    mutationFn: triggerPlexRefresh,
  })

  if (isLoading) return <p className="text-sm text-gray-400">Loading…</p>

  return (
    <div className="max-w-lg space-y-5">
      <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Plex integration</h2>

      <label className="block text-sm">
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">Server URL</span>
        <input
          type="text"
          placeholder="http://plex.local:32400"
          value={baseUrl}
          onChange={(e) => setBaseUrl(e.target.value)}
          className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
        />
      </label>

      <label className="block text-sm">
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Token {settings?.has_token && <span className="text-gray-400">(configured — leave blank to keep)</span>}
        </span>
        <input
          type="password"
          placeholder={settings?.has_token ? '••••••••' : 'Plex auth token'}
          value={token}
          onChange={(e) => setToken(e.target.value)}
          className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
        />
      </label>

      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={saveMutation.isPending || !baseUrl}
          onClick={() => saveMutation.mutate()}
          className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
        >
          {saveMutation.isPending ? 'Saving…' : 'Save'}
        </button>
        <button
          type="button"
          disabled={testMutation.isPending}
          onClick={() => testMutation.mutate()}
          className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
        >
          {testMutation.isPending ? 'Testing…' : 'Test connection'}
        </button>
      </div>

      {testResult && (
        <p className={`text-sm ${testResult.ok ? 'text-green-600 dark:text-green-400' : 'text-red-600 dark:text-red-400'}`}>
          {testResult.ok ? `Connected to "${testResult.server_name}".` : testResult.error}
        </p>
      )}

      <div className="border-t border-gray-200 pt-5 dark:border-gray-800">
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Plex library
        </span>
        <p className="mb-2 text-sm text-gray-500 dark:text-gray-400">
          The Plex photo library that shows your albums. Refreshing Plex, by hand or after an
          export, rescans this library.
        </p>
        <div className="flex items-center gap-2">
          <select
            value={sectionId}
            onChange={(e) => {
              setSectionId(e.target.value)
              saveSectionMutation.mutate(e.target.value)
            }}
            className="flex-1 rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
          >
            <option value="">Not set</option>
            {(sections ?? []).map((section) => (
              <option key={section.key ?? ''} value={section.key ?? ''}>
                {section.title} ({section.type})
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={loadingSections}
            onClick={() => loadSections()}
            className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
          >
            {loadingSections ? 'Loading…' : 'Load libraries'}
          </button>
        </div>
        {sectionsError && !loadingSections && (
          <p className="mt-1.5 text-sm text-red-600 dark:text-red-400">
            Couldn't load libraries: {sectionsError.message}
          </p>
        )}
      </div>

      <div className="border-t border-gray-200 pt-5 dark:border-gray-800">
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={autoRefresh}
            onChange={(e) => {
              setAutoRefresh(e.target.checked)
              autoRefreshMutation.mutate(e.target.checked)
            }}
          />
          Auto-refresh Plex after exporting to a Plex-visible album
        </label>
      </div>

      <div className="border-t border-gray-200 pt-5 dark:border-gray-800">
        <button
          type="button"
          disabled={manualRefreshMutation.isPending}
          onClick={() => manualRefreshMutation.mutate()}
          className="rounded-lg border border-gray-300 px-3.5 py-2 text-sm font-medium hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800"
        >
          {manualRefreshMutation.isPending ? 'Refreshing…' : 'Refresh Plex now'}
        </button>
        {manualRefreshMutation.isSuccess && (
          <span className="ml-2 text-xs text-gray-400">
            {manualRefreshMutation.data.ok ? 'Refresh triggered.' : 'Refresh request failed.'}
          </span>
        )}
      </div>
    </div>
  )
}
