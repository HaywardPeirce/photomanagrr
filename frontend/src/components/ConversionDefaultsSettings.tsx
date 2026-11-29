import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getConversionDefaults, updateConversionDefaults } from '../api/client'

export function ConversionDefaultsSettings() {
  const queryClient = useQueryClient()
  const { data, isLoading } = useQuery({
    queryKey: ['conversion-defaults'],
    queryFn: getConversionDefaults,
  })
  const [format, setFormat] = useState<'JPEG' | 'AVIF'>('JPEG')
  const [quality, setQuality] = useState(90)

  useEffect(() => {
    if (!data) return
    setFormat(data.default_convert_format as 'JPEG' | 'AVIF')
    setQuality(data.default_convert_quality)
  }, [data])

  const saveMutation = useMutation({
    mutationFn: () =>
      updateConversionDefaults({ default_convert_format: format, default_convert_quality: quality }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['conversion-defaults'] }),
  })

  if (isLoading) return <p className="text-sm text-gray-400">Loading…</p>

  return (
    <div className="max-w-sm space-y-4">
      <h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">Conversion defaults</h2>
      <p className="text-xs text-gray-400">
        Used automatically to generate the viewable version when a photo is imported, and
        whenever any other conversion or export doesn't specify its own format/quality.
        Individual conversions can still override these from the Library view.
      </p>

      <label className="block text-sm">
        <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-gray-500">
          Default output format
        </span>
        <select
          value={format}
          onChange={(e) => setFormat(e.target.value as 'JPEG' | 'AVIF')}
          className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm dark:border-gray-700 dark:bg-gray-900"
        >
          <option value="JPEG">JPEG</option>
          <option value="AVIF">AVIF</option>
        </select>
      </label>

      <label className="block text-sm">
        <span className="flex justify-between text-xs font-medium uppercase tracking-wide text-gray-500">
          <span>Quality</span>
          <span>{quality}</span>
        </span>
        <input
          type="range"
          min={1}
          max={100}
          value={quality}
          onChange={(e) => setQuality(Number(e.target.value))}
          className="w-full"
        />
      </label>

      <button
        type="button"
        disabled={saveMutation.isPending}
        onClick={() => saveMutation.mutate()}
        className="rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
      >
        {saveMutation.isPending ? 'Saving…' : 'Save'}
      </button>
    </div>
  )
}
