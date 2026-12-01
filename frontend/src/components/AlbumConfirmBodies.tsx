import type { Album } from '../api/client'

/** What deleting an album does, shared by the album page and the layout tree. */
export function AlbumDeleteBody({ album, childCount }: { album: Album; childCount: number }) {
  const parentName = album.ancestors.at(-1)?.name
  return (
    <>
      <p>
        {album.mode === 'plex_visible'
          ? "This also removes the album's folder of symlinks from your Plex media share, so the album disappears from Plex. The photos themselves and their converted copies stay in photomanagrr."
          : 'The photos themselves stay in your library — only the album is removed.'}
      </p>
      {childCount > 0 && (
        <p>
          Its {childCount} album(s) move up to {parentName ? `"${parentName}"` : 'the top level'}.
        </p>
      )}
      {album.folder_sources.length > 0 && (
        <p>
          Its folder won't get a new album in later scans. You can undo that in Settings → Folder
          albums.
        </p>
      )}
    </>
  )
}

export function AlbumFlattenBody({ album }: { album: Album }) {
  return (
    <>
      <p>
        The photos from every album inside "{album.name}" move into it, and those albums are
        deleted. It becomes one album in Plex.
      </p>
      {album.folder_sources.length > 0 && (
        <p>Folders found inside it in later scans will join "{album.name}" too.</p>
      )}
    </>
  )
}
