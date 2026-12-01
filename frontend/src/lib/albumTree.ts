import type { Album } from '../api/client'

/** 'Slides / 1974 / Roll 1' */
export function albumPath(album: Album): string {
  return [...album.ancestors.map((a) => a.name), album.name].join(' / ')
}

/** Albums in tree order (each parent followed by its children), for lists
 *  that show every album at once. */
export function sortByPath(albums: Album[]): Album[] {
  const key = (album: Album) => [...album.ancestors.map((a) => a.name), album.name]
  return [...albums].sort((a, b) => {
    const ka = key(a)
    const kb = key(b)
    for (let i = 0; i < Math.min(ka.length, kb.length); i++) {
      const cmp = ka[i].localeCompare(kb[i], undefined, { sensitivity: 'base', numeric: true })
      if (cmp !== 0) return cmp
    }
    return ka.length - kb.length
  })
}

/** The album and every album below it. */
export function subtreeIds(albums: Album[], rootId: number): Set<number> {
  const ids = new Set([rootId])
  let grew = true
  while (grew) {
    grew = false
    for (const album of albums) {
      if (album.parent_id !== null && ids.has(album.parent_id) && !ids.has(album.id)) {
        ids.add(album.id)
        grew = true
      }
    }
  }
  return ids
}

/** "Example photos/2006/Canmore": where a folder album's photos come from. */
export function folderLabel(source: Album['folder_sources'][number]): string {
  return [source.library_root_label, source.folder_path].filter(Boolean).join('/')
}
