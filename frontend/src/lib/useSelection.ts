import { useCallback, useRef, useState } from 'react'

export function useSelection(orderedIds: number[]) {
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const lastClickedRef = useRef<number | null>(null)

  const toggle = useCallback((id: number) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
    lastClickedRef.current = id
  }, [])

  const selectRange = useCallback(
    (id: number) => {
      const last = lastClickedRef.current
      if (last === null) {
        toggle(id)
        return
      }
      const lastIndex = orderedIds.indexOf(last)
      const nextIndex = orderedIds.indexOf(id)
      if (lastIndex === -1 || nextIndex === -1) {
        toggle(id)
        return
      }
      const [start, end] = lastIndex < nextIndex ? [lastIndex, nextIndex] : [nextIndex, lastIndex]
      setSelected((prev) => {
        const next = new Set(prev)
        for (let i = start; i <= end; i++) next.add(orderedIds[i])
        return next
      })
      lastClickedRef.current = id
    },
    [orderedIds, toggle],
  )

  const clear = useCallback(() => {
    setSelected(new Set())
    lastClickedRef.current = null
  }, [])

  const enterSelectionMode = useCallback((id: number) => {
    setSelected(new Set([id]))
    lastClickedRef.current = id
  }, [])

  return {
    selected,
    toggle,
    selectRange,
    clear,
    enterSelectionMode,
    isSelecting: selected.size > 0,
  }
}
