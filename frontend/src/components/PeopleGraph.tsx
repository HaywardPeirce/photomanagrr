import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Link } from 'react-router-dom'
import type { PeopleGraph as PeopleGraphData, PeopleGraphPerson } from '../api/client'

interface Point {
  x: number
  y: number
}

const PADDING = 56
// Roughly the most room, in pixels, the layout gives each person.
const MAX_SPACING = 170
// The bottom row(s) of people who aren't in a photo with anyone else.
const LONER_SPACING = 96
const LONER_ROW_HEIGHT = 96
const ITERATIONS = 400
// Counts are written on every line when there are few enough to stay legible.
const MAX_ALWAYS_LABELLED_LINKS = 25

function radiusFor(person: PeopleGraphPerson): number {
  return Math.min(34, 18 + 3 * Math.sqrt(person.photo_count))
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join('')
}

/** A force-directed layout (Fruchterman-Reingold): people push apart, lines
 *  pull the people they join together (a little harder the more photos they
 *  share), and a weak pull to the middle keeps people with no lines nearby.
 *  Run to completion up front, so the graph appears settled rather than
 *  animating. Positions are in an `aspect` x 1 box shaped like the view, and
 *  fitted to it when drawn. */
function layout(data: PeopleGraphData, aspect: number): Map<number, Point> {
  const ids = data.people.map((p) => p.id)
  const n = ids.length
  const center = { x: aspect / 2, y: 0.5 }
  const positions = new Map<number, Point>()
  ids.forEach((id, i) => {
    const angle = (2 * Math.PI * i) / Math.max(n, 1)
    positions.set(id, {
      x: center.x + 0.4 * aspect * Math.cos(angle),
      y: center.y + 0.4 * Math.sin(angle),
    })
  })
  if (n < 2) return positions

  const k = Math.sqrt(aspect / n)
  let temperature = 0.1
  for (let step = 0; step < ITERATIONS; step++) {
    const moves = new Map<number, Point>(ids.map((id) => [id, { x: 0, y: 0 }]))
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const a = positions.get(ids[i])!
        const b = positions.get(ids[j])!
        const dx = a.x - b.x
        const dy = a.y - b.y
        const distance = Math.max(Math.hypot(dx, dy), 0.01)
        const push = (k * k) / distance
        const ma = moves.get(ids[i])!
        const mb = moves.get(ids[j])!
        ma.x += (dx / distance) * push
        ma.y += (dy / distance) * push
        mb.x -= (dx / distance) * push
        mb.y -= (dy / distance) * push
      }
    }
    for (const link of data.links) {
      const a = positions.get(link.source)
      const b = positions.get(link.target)
      if (!a || !b) continue
      const dx = a.x - b.x
      const dy = a.y - b.y
      const distance = Math.max(Math.hypot(dx, dy), 0.01)
      const pull = ((distance * distance) / k) * (1 + 0.25 * Math.log2(link.photo_count))
      const ma = moves.get(link.source)!
      const mb = moves.get(link.target)!
      ma.x -= (dx / distance) * pull
      ma.y -= (dy / distance) * pull
      mb.x += (dx / distance) * pull
      mb.y += (dy / distance) * pull
    }
    for (const id of ids) {
      const p = positions.get(id)!
      const m = moves.get(id)!
      m.x += (center.x - p.x) * k * 0.5
      m.y += (center.y - p.y) * k * 0.5
      const length = Math.max(Math.hypot(m.x, m.y), 1e-9)
      const step = Math.min(length, temperature)
      p.x += (m.x / length) * step
      p.y += (m.y / length) * step
    }
    temperature *= 0.99
  }
  return positions
}

/** Turns the layout so its long side runs along the view's long side
 *  (force layouts come out at an arbitrary angle). */
function alignToView(positions: Map<number, Point>, width: number, height: number) {
  const points = [...positions.values()]
  const n = points.length
  if (n < 2) return positions
  const mx = points.reduce((sum, p) => sum + p.x, 0) / n
  const my = points.reduce((sum, p) => sum + p.y, 0) / n
  let sxx = 0
  let syy = 0
  let sxy = 0
  for (const p of points) {
    sxx += (p.x - mx) ** 2
    syy += (p.y - my) ** 2
    sxy += (p.x - mx) * (p.y - my)
  }
  const longAxis = 0.5 * Math.atan2(2 * sxy, sxx - syy)
  const angle = (width >= height ? 0 : Math.PI / 2) - longAxis
  const cos = Math.cos(angle)
  const sin = Math.sin(angle)
  const turned = new Map<number, Point>()
  for (const [id, p] of positions) {
    const dx = p.x - mx
    const dy = p.y - my
    turned.set(id, { x: dx * cos - dy * sin, y: dx * sin + dy * cos })
  }
  return turned
}

/** Fits layout positions into a width x height view. */
function fit(layoutPositions: Map<number, Point>, width: number, height: number): Map<number, Point> {
  const positions = alignToView(layoutPositions, width, height)
  const points = [...positions.values()]
  const minX = Math.min(...points.map((p) => p.x))
  const maxX = Math.max(...points.map((p) => p.x))
  const minY = Math.min(...points.map((p) => p.y))
  const maxY = Math.max(...points.map((p) => p.y))
  const spanX = Math.max(maxX - minX, 1e-6)
  const spanY = Math.max(maxY - minY, 1e-6)
  // Fill the view, but don't spread a small graph across a big screen.
  const maxScale = MAX_SPACING * Math.sqrt(positions.size)
  const fitX = (width - 2 * PADDING) / spanX
  const fitY = (height - 2 * PADDING) / spanY
  const scale = Math.min(fitX, fitY, maxScale)
  // Stretch up to 2x along the other side, so a long thin layout still uses
  // the room it has.
  const scaleX = Math.min(fitX, scale * 2, maxScale)
  const scaleY = Math.min(fitY, scale * 2, maxScale)
  // Centre the drawing; a single person (no span) lands in the middle.
  const offsetX = (width - spanX * scaleX) / 2
  const offsetY = (height - spanY * scaleY) / 2
  const fitted = new Map<number, Point>()
  for (const [id, p] of positions) {
    fitted.set(
      id,
      points.length === 1
        ? { x: width / 2, y: height / 2 }
        : { x: offsetX + (p.x - minX) * scaleX, y: offsetY + (p.y - minY) * scaleY },
    )
  }
  return fitted
}

/** Nudges apart people whose circles or names overlap after fitting, and
 *  keeps everyone inside the view. Mutates `positions`. */
function separate(
  positions: Map<number, Point>,
  radii: Map<number, number>,
  width: number,
  height: number,
): void {
  const ids = [...positions.keys()]
  // Names sit under the circles, so leave room for one between neighbours.
  const gap = 28
  for (let round = 0; round < 60; round++) {
    let moved = false
    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const a = positions.get(ids[i])!
        const b = positions.get(ids[j])!
        const need = radii.get(ids[i])! + radii.get(ids[j])! + gap
        let dx = b.x - a.x
        let dy = b.y - a.y
        let distance = Math.hypot(dx, dy)
        if (distance >= need) continue
        if (distance < 0.01) {
          dx = 1
          dy = 0
          distance = 1
        }
        const push = (need - distance) / 2
        a.x -= (dx / distance) * push
        a.y -= (dy / distance) * push
        b.x += (dx / distance) * push
        b.y += (dy / distance) * push
        moved = true
      }
    }
    for (const id of ids) {
      const p = positions.get(id)!
      const r = radii.get(id)!
      p.x = Math.min(Math.max(p.x, r + 8), width - r - 8)
      p.y = Math.min(Math.max(p.y, r + 8), height - r - 24)
    }
    if (!moved) break
  }
}

/** Who appears in photos with whom: a line between two people for every
 *  photo they're both tagged in, thicker the more they share. */
export function PeopleGraph({ data }: { data: PeopleGraphData }) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState<{ width: number; height: number } | null>(null)
  const [dragged, setDragged] = useState<Map<number, Point>>(new Map())
  const [hoverId, setHoverId] = useState<number | null>(null)
  const dragRef = useRef<{ id: number; start: Point; moved: boolean } | null>(null)

  useEffect(() => {
    const element = containerRef.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      setSize({ width, height })
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  // People in no photos with anyone else go in a row along the bottom rather
  // than into the layout, where they'd drift off and squash everyone else.
  const { linked, loners } = useMemo(() => {
    const ids = new Set(data.links.flatMap((l) => [l.source, l.target]))
    return {
      linked: { people: data.people.filter((p) => ids.has(p.id)), links: data.links },
      loners: data.people.filter((p) => !ids.has(p.id)),
    }
  }, [data])
  const lonerRows = size ? Math.ceil((loners.length * LONER_SPACING) / Math.max(size.width, 1)) : 0
  const graphHeight = size ? size.height - lonerRows * LONER_ROW_HEIGHT : 0
  // Rounded, so small resizes reuse the layout instead of recomputing it.
  const aspect = size ? Math.round((size.width / Math.max(graphHeight, 1)) * 10) / 10 : 1
  const unitPositions = useMemo(() => layout(linked, aspect), [linked, aspect])
  const radii = useMemo(() => new Map(data.people.map((p) => [p.id, radiusFor(p)])), [data])
  const settled = useMemo(() => {
    if (!size) return null
    const fitted =
      linked.people.length > 0 ? fit(unitPositions, size.width, graphHeight) : new Map<number, Point>()
    separate(fitted, radii, size.width, graphHeight)
    const perRow = Math.max(1, Math.floor(size.width / LONER_SPACING))
    loners.forEach((person, i) => {
      const row = Math.floor(i / perRow)
      const inRow = Math.min(perRow, loners.length - row * perRow)
      fitted.set(person.id, {
        x: size.width / 2 + ((i % perRow) - (inRow - 1) / 2) * LONER_SPACING,
        y: graphHeight + row * LONER_ROW_HEIGHT + LONER_ROW_HEIGHT / 2 - 8,
      })
    })
    return fitted
  }, [unitPositions, radii, size, graphHeight, linked, loners])
  const positions = useMemo(() => {
    if (!settled) return null
    const result = new Map(settled)
    for (const [id, p] of dragged) result.set(id, p)
    return result
  }, [settled, dragged])

  // A new layout (people or links changed) or a resize starts from scratch.
  useEffect(() => setDragged(new Map()), [settled])

  const maxShared = Math.max(1, ...data.links.map((l) => l.photo_count))
  const neighbours = useMemo(() => {
    if (hoverId === null) return null
    const ids = new Set([hoverId])
    for (const link of data.links) {
      if (link.source === hoverId) ids.add(link.target)
      if (link.target === hoverId) ids.add(link.source)
    }
    return ids
  }, [hoverId, data.links])
  const labelAll = data.links.length <= MAX_ALWAYS_LABELLED_LINKS
  const names = new Map(data.people.map((p) => [p.id, p.name]))

  function toLocal(e: PointerEvent): Point {
    const rect = containerRef.current!.getBoundingClientRect()
    return { x: e.clientX - rect.left, y: e.clientY - rect.top }
  }

  function onPointerDown(e: PointerEvent, id: number) {
    if (e.button !== 0) return
    ;(e.currentTarget as Element).setPointerCapture(e.pointerId)
    dragRef.current = { id, start: toLocal(e), moved: false }
  }

  function onPointerMove(e: PointerEvent) {
    const drag = dragRef.current
    if (!drag || !size) return
    const point = toLocal(e)
    if (!drag.moved && Math.hypot(point.x - drag.start.x, point.y - drag.start.y) < 4) return
    drag.moved = true
    const clamped = {
      x: Math.min(Math.max(point.x, 0), size.width),
      y: Math.min(Math.max(point.y, 0), size.height),
    }
    setDragged((prev) => new Map(prev).set(drag.id, clamped))
  }

  return (
    <div ref={containerRef} className="relative h-full w-full touch-none select-none">
      {positions && size && (
        <svg width={size.width} height={size.height} onPointerMove={onPointerMove}>
          {data.links.map((link) => {
            const a = positions.get(link.source)
            const b = positions.get(link.target)
            if (!a || !b) return null
            const faded = neighbours && !(neighbours.has(link.source) && neighbours.has(link.target))
            const label = `${names.get(link.source)} & ${names.get(link.target)}: ${link.photo_count} photo${link.photo_count === 1 ? '' : 's'} together`
            return (
              <Link
                key={`${link.source}-${link.target}`}
                to={`/library?person=${link.source},${link.target}&together=1`}
                aria-label={label}
                className={`group transition-opacity ${faded ? 'opacity-15' : ''}`}
              >
                <title>{label}</title>
                {/* Wide invisible stroke: an easier target than the line itself. */}
                <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="transparent" strokeWidth={14} />
                <line
                  x1={a.x}
                  y1={a.y}
                  x2={b.x}
                  y2={b.y}
                  strokeWidth={1.5 + 6 * (link.photo_count / maxShared)}
                  strokeLinecap="round"
                  className="stroke-gray-300 group-hover:stroke-blue-500 dark:stroke-gray-600 dark:group-hover:stroke-blue-400"
                />
                <text
                  x={(a.x + b.x) / 2}
                  y={(a.y + b.y) / 2}
                  dy="-0.5em"
                  textAnchor="middle"
                  className={`fill-gray-500 text-[11px] font-medium group-hover:fill-blue-600 dark:fill-gray-400 dark:group-hover:fill-blue-300 ${
                    labelAll || neighbours ? '' : 'opacity-0 group-hover:opacity-100'
                  }`}
                >
                  {link.photo_count}
                </text>
              </Link>
            )
          })}
          {data.people.map((person) => {
            const p = positions.get(person.id)!
            const r = radiusFor(person)
            const faded = neighbours && !neighbours.has(person.id)
            return (
              <Link
                key={person.id}
                to={`/people/${person.id}?view=graph`}
                aria-label={`${person.name}, in ${person.photo_count} photo${person.photo_count === 1 ? '' : 's'}`}
                draggable={false}
                onClick={(e) => {
                  // The end of a drag isn't a click.
                  if (dragRef.current?.moved) e.preventDefault()
                  dragRef.current = null
                }}
                onPointerDown={(e) => onPointerDown(e, person.id)}
                onPointerUp={() => {
                  if (!dragRef.current?.moved) dragRef.current = null
                }}
                onPointerEnter={() => setHoverId(person.id)}
                onPointerLeave={() => setHoverId(null)}
                className={`cursor-pointer transition-opacity ${faded ? 'opacity-25' : ''}`}
              >
                <title>{`${person.name}: ${person.photo_count} photo${person.photo_count === 1 ? '' : 's'}`}</title>
                <clipPath id={`person-clip-${person.id}`}>
                  <circle cx={p.x} cy={p.y} r={r} />
                </clipPath>
                <circle
                  cx={p.x}
                  cy={p.y}
                  r={r + 2}
                  className={
                    hoverId === person.id
                      ? 'fill-blue-500'
                      : 'fill-white stroke-gray-300 dark:fill-gray-950 dark:stroke-gray-700'
                  }
                />
                {person.profile_picture_url ? (
                  <image
                    href={person.profile_picture_url}
                    x={p.x - r}
                    y={p.y - r}
                    width={2 * r}
                    height={2 * r}
                    clipPath={`url(#person-clip-${person.id})`}
                    preserveAspectRatio="xMidYMid slice"
                  />
                ) : (
                  <>
                    <circle cx={p.x} cy={p.y} r={r} className="fill-gray-100 dark:fill-gray-800" />
                    <text
                      x={p.x}
                      y={p.y}
                      dy="0.35em"
                      textAnchor="middle"
                      className="fill-gray-500 text-xs font-semibold dark:fill-gray-400"
                    >
                      {initials(person.name)}
                    </text>
                  </>
                )}
                <text
                  x={p.x}
                  y={p.y + r + 16}
                  textAnchor="middle"
                  className="fill-gray-800 text-xs font-medium dark:fill-gray-200"
                >
                  {person.name}
                </text>
              </Link>
            )
          })}
        </svg>
      )}
    </div>
  )
}
