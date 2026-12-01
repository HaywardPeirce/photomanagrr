const API_BASE = '/api'

export interface Photo {
  id: number
  library_root_id: number
  relative_path: string
  file_hash: string
  size_bytes: number
  format: string
  width: number | null
  height: number | null
  bit_depth: number | null
  capture_date: string | null
  capture_date_source: string
  location_city: string | null
  location_country: string | null
  location_lat: number | null
  location_lng: number | null
  notes: string | null
  is_missing: boolean
  processing_status: 'pending' | 'processing' | 'ready' | 'failed'
  /** Ingest stage it's at or failed in -- only 'convert' so far. */
  processing_stage: string | null
  /** Plain-language hint when failed. */
  processing_error: string | null
  thumbnail_derivative_id: number | null
  current_derivative_id: number | null
  tags?: Tag[]
  people?: Person[]
  exif_json?: string | null
}

export interface PhotoListResponse {
  items: Photo[]
  total: number
  page: number
  page_size: number
}

export interface LibraryRoot {
  id: number
  root_key: string
  /** The name shown everywhere: custom_label, or else configured_label. */
  label: string
  /** The name from .env (LIBRARY_ROOT_<KEY>_LABEL). */
  configured_label: string
  /** A name given in Settings; null when the .env name is used. */
  custom_label: string | null
  container_path: string
  enabled: boolean
  last_scan_at: string | null
  photo_count: number
}

export type JobStatus = 'queued' | 'running' | 'done' | 'partial' | 'failed' | 'interrupted'

export interface Job {
  id: number
  type: string
  status: JobStatus
  /** 'manual' (a user action) or 'auto' (scheduled, or chained from another job) */
  trigger: 'manual' | 'auto'
  target_type: string | null
  target_id: number | null
  progress_current: number
  progress_total: number
  log_text: string
  error_text: string | null
  summary: string | null
  current_item: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface Tag {
  id: number
  name: string
}

export interface Person {
  id: number
  name: string
  notes: string | null
  /** Their face box cut out of a photo; null when no face box is drawn yet. */
  profile_picture_url?: string | null
  // Present (possibly null) only on Person entries nested in Photo.people --
  // absent on bare Person fetches from listPeople()/getPerson().
  region_x?: number | null
  region_y?: number | null
  region_w?: number | null
  region_h?: number | null
}

export interface PersonAlbum {
  id: number
  name: string
  mode: AlbumMode
}

export interface PersonFace {
  photo_id: number
  image_url: string
}

export interface PersonDetail extends Person {
  photo_count: number
  albums: PersonAlbum[]
  /** The photo picked for the profile picture; null = first face box drawn. */
  profile_photo_id: number | null
  /** Every face box drawn for them, first drawn first. */
  faces: PersonFace[]
}

export interface Derivative {
  id: number
  photo_id: number
  kind: string
  parent_derivative_id: number | null
  format: string
  width: number | null
  height: number | null
  quality: number | null
  /** The edit applied to the parent version, as JSON; null if not an edit. */
  ops_json: string | null
  is_current_viewable: boolean
  created_at: string
}

/** Every file made for the photo: versions, thumbnail and previews. */
export async function listPhotoDerivatives(photoId: number): Promise<Derivative[]> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/derivatives`)
  return unwrap<Derivative[]>(res)
}

export function derivativeFileUrl(derivativeId: number): string {
  return `${API_BASE}/derivatives/${derivativeId}/file`
}

async function unwrap<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.text()
    throw new Error(`${res.status} ${res.statusText}: ${body}`)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export interface PhotoListParams {
  library_root_id?: number
  q?: string
  format?: string
  from?: string
  to?: string
  person?: number[]
  /** Only photos with all of `person`, not any of them. */
  together?: boolean
  tag?: string
  location?: string
  sort?: string
  include_missing?: boolean
  page?: number
  page_size?: number
}

function buildQuery(params: object): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) {
      for (const item of value) search.append(key, String(item))
    } else {
      search.set(key, String(value))
    }
  }
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export async function listPhotos(params: PhotoListParams = {}): Promise<PhotoListResponse> {
  const res = await fetch(`${API_BASE}/photos${buildQuery(params)}`)
  return unwrap<PhotoListResponse>(res)
}

export async function getPhoto(id: number): Promise<Photo> {
  const res = await fetch(`${API_BASE}/photos/${id}`)
  return unwrap<Photo>(res)
}

export interface PhotoUpdate {
  location_city?: string | null
  location_country?: string | null
  location_lat?: number | null
  location_lng?: number | null
  notes?: string | null
  capture_date?: string | null
}

export async function updatePhoto(id: number, update: PhotoUpdate): Promise<Photo> {
  const res = await fetch(`${API_BASE}/photos/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  })
  return unwrap<Photo>(res)
}

export async function addTagToPhoto(photoId: number, tagName: string): Promise<Photo> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/tags/${encodeURIComponent(tagName)}`, {
    method: 'POST',
  })
  return unwrap<Photo>(res)
}

export async function removeTagFromPhoto(photoId: number, tagName: string): Promise<Photo> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/tags/${encodeURIComponent(tagName)}`, {
    method: 'DELETE',
  })
  return unwrap<Photo>(res)
}

export interface FaceRegion {
  x: number
  y: number
  w: number
  h: number
}

export async function addPersonToPhoto(
  photoId: number,
  personId: number,
  region?: FaceRegion,
): Promise<Photo> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/people/${personId}`, {
    method: 'POST',
    ...(region
      ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(region) }
      : {}),
  })
  return unwrap<Photo>(res)
}

export async function removePersonFromPhoto(photoId: number, personId: number): Promise<Photo> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/people/${personId}`, { method: 'DELETE' })
  return unwrap<Photo>(res)
}

export async function clearPersonRegion(photoId: number, personId: number): Promise<Photo> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/people/${personId}/region`, {
    method: 'DELETE',
  })
  return unwrap<Photo>(res)
}

export async function createPerson(name: string): Promise<Person> {
  const res = await fetch(`${API_BASE}/people`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  })
  return unwrap<Person>(res)
}

export interface BulkTagOptions {
  add_tags?: string[]
  remove_tags?: string[]
  add_people?: number[]
  remove_people?: number[]
  location_city?: string | null
  location_country?: string | null
  notes_append?: string | null
}

export async function bulkTagPhotos(
  photoIds: number[],
  options: BulkTagOptions,
): Promise<{ updated: number }> {
  const res = await fetch(`${API_BASE}/photos/bulk/tag`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_ids: photoIds, ...options }),
  })
  return unwrap<{ updated: number }>(res)
}

export async function listLibraryRoots(): Promise<LibraryRoot[]> {
  const res = await fetch(`${API_BASE}/settings/library-roots`)
  return unwrap<LibraryRoot[]>(res)
}

/** null goes back to the name from .env. */
export async function renameLibraryRoot(id: number, label: string | null): Promise<LibraryRoot> {
  const res = await fetch(`${API_BASE}/settings/library-roots/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ label }),
  })
  return unwrap<LibraryRoot>(res)
}

export async function scanLibraryRoot(id: number): Promise<Job> {
  const res = await fetch(`${API_BASE}/settings/library-roots/${id}/scan`, { method: 'POST' })
  return unwrap<Job>(res)
}

export interface MediaPaths {
  family_media_container_path: string
  derivatives_dir: string
  plex_export_dir: string
}

export async function getMediaPaths(): Promise<MediaPaths> {
  const res = await fetch(`${API_BASE}/settings/media-paths`)
  return unwrap<MediaPaths>(res)
}

export async function listJobs(
  params: {
    /** One status, or several comma-separated ("queued,running"). */
    status?: string
    job_type?: string
    target_type?: string
    target_id?: number
    limit?: number
  } = {},
): Promise<Job[]> {
  const res = await fetch(`${API_BASE}/jobs${buildQuery(params)}`)
  return unwrap<Job[]>(res)
}

export async function getJob(id: number): Promise<Job> {
  const res = await fetch(`${API_BASE}/jobs/${id}`)
  return unwrap<Job>(res)
}

export interface ConvertOptions {
  format?: string
  quality?: number
}

export async function convertPhoto(photoId: number, options: ConvertOptions = {}): Promise<Job> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/convert`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(options),
  })
  return unwrap<Job>(res)
}

export async function editPhoto(
  photoId: number,
  baseDerivativeId: number | null,
  ops: object[],
): Promise<Job> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/edit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ base_derivative_id: baseDerivativeId, ops }),
  })
  return unwrap<Job>(res)
}

export async function bulkConvertPhotos(
  photoIds: number[],
  options: ConvertOptions = {},
): Promise<Job[]> {
  const res = await fetch(`${API_BASE}/photos/bulk/convert`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_ids: photoIds, ...options }),
  })
  return unwrap<Job[]>(res)
}

export async function listTags(): Promise<Tag[]> {
  const res = await fetch(`${API_BASE}/tags`)
  return unwrap<Tag[]>(res)
}

export async function listPeople(): Promise<Person[]> {
  const res = await fetch(`${API_BASE}/people`)
  return unwrap<Person[]>(res)
}

export type AlbumMode = 'tool_only' | 'plex_visible'

export interface AlbumFolderSource {
  library_root_id: number
  library_root_label: string
  folder_path: string
  /** Flattened: folders found below it later join this album too. */
  include_subfolders: boolean
}

export interface Album {
  id: number
  name: string
  parent_id: number | null
  mode: AlbumMode
  export_slug: string | null
  cover_photo_id: number | null
  created_at: string
  updated_at: string
  photo_count: number
  /** Distinct photos in this album and every album inside it. */
  total_photo_count: number
  child_count: number
  cover_thumbnail_derivative_id: number | null
  /** Top level first, ending with the parent. */
  ancestors: { id: number; name: string }[]
  /** Folders its photos come from; empty for a hand-made album. */
  folder_sources: AlbumFolderSource[]
  /** Photos removed by hand that its folders still contain. */
  excluded_count: number
}

export async function listAlbums(): Promise<Album[]> {
  const res = await fetch(`${API_BASE}/albums`)
  return unwrap<Album[]>(res)
}

export async function listPhotoAlbums(photoId: number): Promise<Album[]> {
  const res = await fetch(`${API_BASE}/photos/${photoId}/albums`)
  return unwrap<Album[]>(res)
}

export async function getAlbum(id: number): Promise<Album> {
  const res = await fetch(`${API_BASE}/albums/${id}`)
  return unwrap<Album>(res)
}

export async function createAlbum(
  name: string,
  mode: AlbumMode = 'tool_only',
  parentId: number | null = null,
): Promise<Album> {
  const res = await fetch(`${API_BASE}/albums`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, mode, parent_id: parentId }),
  })
  return unwrap<Album>(res)
}

async function postAlbumAction(id: number, action: string, body?: unknown): Promise<Album> {
  const res = await fetch(`${API_BASE}/albums/${id}/${action}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return unwrap<Album>(res)
}

/** parentId null moves it to the top level. */
export function moveAlbum(id: number, parentId: number | null): Promise<Album> {
  return postAlbumAction(id, 'move', { parent_id: parentId })
}

/** Merges album `id` into `targetId`; `id` is deleted. Returns the target,
 * renamed to `name` when given. */
export function combineAlbum(id: number, targetId: number, name?: string): Promise<Album> {
  return postAlbumAction(id, 'combine', { target_id: targetId, name })
}

export function flattenAlbum(id: number): Promise<Album> {
  return postAlbumAction(id, 'flatten')
}

export function restoreRemovedPhotos(id: number): Promise<Album> {
  return postAlbumAction(id, 'restore-removed')
}

export interface FolderAlbumRule {
  id: number
  library_root_id: number
  library_root_label: string
  folder_path: string
  plex_visible: boolean
  last_synced_at: string | null
  created_at: string
  album_count: number
  /** Folders whose album was deleted, so they're left out. */
  left_out_count: number
}

export async function listFolderAlbumRules(): Promise<FolderAlbumRule[]> {
  const res = await fetch(`${API_BASE}/folder-album-rules`)
  return unwrap<FolderAlbumRule[]>(res)
}

export async function createFolderAlbumRule(
  libraryRootId: number,
  folderPath: string,
  plexVisible: boolean,
): Promise<FolderAlbumRule> {
  const res = await fetch(`${API_BASE}/folder-album-rules`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      library_root_id: libraryRootId,
      folder_path: folderPath,
      plex_visible: plexVisible,
    }),
  })
  return unwrap<FolderAlbumRule>(res)
}

export async function updateFolderAlbumRule(
  id: number,
  update: { plex_visible?: boolean; folder_path?: string },
): Promise<FolderAlbumRule> {
  const res = await fetch(`${API_BASE}/folder-album-rules/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  })
  return unwrap<FolderAlbumRule>(res)
}

export async function deleteFolderAlbumRule(id: number): Promise<void> {
  const res = await fetch(`${API_BASE}/folder-album-rules/${id}`, { method: 'DELETE' })
  await unwrap<{ ok: boolean }>(res)
}

export async function syncFolderAlbumRule(id: number): Promise<Job> {
  const res = await fetch(`${API_BASE}/folder-album-rules/${id}/sync`, { method: 'POST' })
  return unwrap<Job>(res)
}

export async function restoreLeftOutFolders(id: number): Promise<Job> {
  const res = await fetch(`${API_BASE}/folder-album-rules/${id}/restore-left-out`, {
    method: 'POST',
  })
  return unwrap<Job>(res)
}

export async function listLibraryFolders(
  rootId: number,
  path: string,
): Promise<{ path: string; folders: string[] }> {
  const res = await fetch(
    `${API_BASE}/library-roots/${rootId}/folders?path=${encodeURIComponent(path)}`,
  )
  return unwrap<{ path: string; folders: string[] }>(res)
}

export async function renameAlbum(id: number, name: string): Promise<Album> {
  const res = await fetch(`${API_BASE}/albums/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  })
  return unwrap<Album>(res)
}

export async function deleteAlbum(id: number): Promise<void> {
  const res = await fetch(`${API_BASE}/albums/${id}`, { method: 'DELETE' })
  await unwrap<{ ok: boolean }>(res)
}

export async function setAlbumMode(id: number, mode: AlbumMode): Promise<Album> {
  const res = await fetch(`${API_BASE}/albums/${id}/mode`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  })
  return unwrap<Album>(res)
}

export interface AlbumPhotoListParams {
  q?: string
  format?: string
  from?: string
  to?: string
  person?: number[]
  /** Only photos with all of `person`, not any of them. */
  together?: boolean
  tag?: string
  location?: string
  sort?: string
  include_missing?: boolean
  page?: number
  page_size?: number
}

export async function listAlbumPhotos(
  albumId: number,
  params: AlbumPhotoListParams = {},
): Promise<PhotoListResponse> {
  const res = await fetch(`${API_BASE}/albums/${albumId}/photos${buildQuery(params)}`)
  return unwrap<PhotoListResponse>(res)
}

export async function addPhotosToAlbum(
  albumId: number,
  photoIds: number[],
): Promise<{ added: number }> {
  const res = await fetch(`${API_BASE}/albums/${albumId}/photos/bulk`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_ids: photoIds }),
  })
  return unwrap<{ added: number }>(res)
}

export async function removePhotosFromAlbum(
  albumId: number,
  photoIds: number[],
): Promise<{ removed: number }> {
  const res = await fetch(`${API_BASE}/albums/${albumId}/photos/bulk`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_ids: photoIds, remove: true }),
  })
  return unwrap<{ removed: number }>(res)
}

export interface PlexSettings {
  plex_base_url: string | null
  plex_section_id: string | null
  plex_auto_refresh: boolean
  has_token: boolean
}

export interface PlexSettingsUpdate {
  plex_base_url?: string
  plex_token?: string
  plex_section_id?: string
  plex_auto_refresh?: boolean
}

export interface PlexTestResult {
  ok: boolean
  server_name: string | null
  error: string | null
}

export interface PlexSection {
  key: string | null
  title: string | null
  type: string | null
}

export async function getPlexSettings(): Promise<PlexSettings> {
  const res = await fetch(`${API_BASE}/settings/plex`)
  return unwrap<PlexSettings>(res)
}

export async function updatePlexSettings(update: PlexSettingsUpdate): Promise<PlexSettings> {
  const res = await fetch(`${API_BASE}/settings/plex`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  })
  return unwrap<PlexSettings>(res)
}

export async function testPlexConnection(): Promise<PlexTestResult> {
  const res = await fetch(`${API_BASE}/settings/plex/test`, { method: 'POST' })
  return unwrap<PlexTestResult>(res)
}

export async function listPlexSections(): Promise<PlexSection[]> {
  const res = await fetch(`${API_BASE}/settings/plex/sections`)
  return unwrap<PlexSection[]>(res)
}

export async function triggerPlexRefresh(): Promise<{ ok: boolean }> {
  const res = await fetch(`${API_BASE}/settings/plex/refresh`, { method: 'POST' })
  return unwrap<{ ok: boolean }>(res)
}

export interface ConversionDefaults {
  default_convert_format: string
  default_convert_quality: number
}

export async function getConversionDefaults(): Promise<ConversionDefaults> {
  const res = await fetch(`${API_BASE}/settings/conversion-defaults`)
  return unwrap<ConversionDefaults>(res)
}

export async function updateConversionDefaults(
  update: Partial<ConversionDefaults>,
): Promise<ConversionDefaults> {
  const res = await fetch(`${API_BASE}/settings/conversion-defaults`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  })
  return unwrap<ConversionDefaults>(res)
}

export function backupDatabaseUrl(): string {
  return `${API_BASE}/settings/backup/database`
}

export interface StorageSummary {
  library_bytes: number
  derivatives_bytes: number
  plex_export_bytes: number
  derivative_counts: Record<string, number>
  orphaned_file_count: number
}

export async function getStorageSummary(): Promise<StorageSummary> {
  const res = await fetch(`${API_BASE}/settings/storage`)
  return unwrap<StorageSummary>(res)
}

export async function writeMetadataToCopies(): Promise<Job> {
  const res = await fetch(`${API_BASE}/settings/storage/write-metadata`, { method: 'POST' })
  return unwrap<Job>(res)
}

export async function purgeUnusedDerivatives(): Promise<Job> {
  const res = await fetch(`${API_BASE}/settings/storage/purge-unused-derivatives`, {
    method: 'POST',
  })
  return unwrap<Job>(res)
}

export async function regenerateThumbnails(): Promise<Job> {
  const res = await fetch(`${API_BASE}/settings/storage/regenerate-thumbnails`, {
    method: 'POST',
  })
  return unwrap<Job>(res)
}

/** One line from the backend's in-memory log buffer: the same structured
 *  fields as the JSON stdout line, plus whatever fields the call site added. */
export interface LogEntry {
  seq: number
  timestamp: string
  level: string
  module: string
  event: string
  exception?: string
  [field: string]: unknown
}

export async function listRecentLogs(
  params: { level?: string; module?: string; limit?: number } = {},
): Promise<LogEntry[]> {
  const res = await fetch(`${API_BASE}/system/logs${buildQuery(params)}`)
  return unwrap<LogEntry[]>(res)
}

export interface PeopleGraphPerson extends Person {
  photo_count: number
}

export interface PeopleGraphLink {
  source: number
  target: number
  /** Photos both people are tagged in. */
  photo_count: number
}

export interface PeopleGraph {
  people: PeopleGraphPerson[]
  links: PeopleGraphLink[]
}

export async function getPeopleGraph(): Promise<PeopleGraph> {
  const res = await fetch(`${API_BASE}/people/graph`)
  return unwrap<PeopleGraph>(res)
}

export async function getPerson(personId: number): Promise<PersonDetail> {
  const res = await fetch(`${API_BASE}/people/${personId}`)
  return unwrap<PersonDetail>(res)
}

export async function renamePerson(personId: number, name: string): Promise<Person> {
  const res = await fetch(`${API_BASE}/people/${personId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  })
  return unwrap<Person>(res)
}

/** null goes back to the first face box drawn for them. */
export async function setProfilePhoto(personId: number, photoId: number | null): Promise<Person> {
  const res = await fetch(`${API_BASE}/people/${personId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_photo_id: photoId }),
  })
  return unwrap<Person>(res)
}

export async function updatePersonNotes(personId: number, notes: string): Promise<Person> {
  const res = await fetch(`${API_BASE}/people/${personId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ notes: notes || null }),
  })
  return unwrap<Person>(res)
}

export async function mergePerson(personId: number, targetPersonId: number): Promise<Person> {
  const res = await fetch(`${API_BASE}/people/${personId}/merge`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ target_person_id: targetPersonId }),
  })
  return unwrap<Person>(res)
}

export type ActivityLevel = 'info' | 'warn' | 'error'

export interface ActivityEntry {
  id: number
  created_at: string
  level: ActivityLevel
  category: string
  action: string
  message: string
  entity_type: string | null
  entity_id: number | null
  /** Ingest entries carry stage, outcome, runId, itemId and trigger here. */
  data: Record<string, unknown> | null
}

export interface ActivityPage {
  items: ActivityEntry[]
  next_before_id: number | null
}

export interface ActivityFilters {
  level?: string
  category?: string
  action?: string
  stage?: string
  outcome?: string
  q?: string
  run_id?: string
  entity_type?: string
  entity_id?: string
  before_id?: number
  limit?: number
}

export async function listActivity(filters: ActivityFilters = {}): Promise<ActivityPage> {
  const res = await fetch(`${API_BASE}/activity${buildQuery(filters)}`)
  return unwrap<ActivityPage>(res)
}

/** The server's action registry: labels and filter options come from here
 *  so they always match what the server writes. */
export interface ActivityRegistry {
  actions: Record<string, { label: string; level: ActivityLevel; category: string }>
  categories: string[]
  levels: ActivityLevel[]
  stages: string[]
  outcomes: string[]
}

export async function getActivityRegistry(): Promise<ActivityRegistry> {
  const res = await fetch(`${API_BASE}/activity/actions`)
  return unwrap<ActivityRegistry>(res)
}

export interface ScheduledTask {
  key: string
  label: string
  description: string
  schedule: string
  enabled: boolean
  running: boolean
  next_run_at: string | null
  /** Next run in the server's time zone, matching `schedule`. */
  next_run_local: string | null
  last_run_at: string | null
  last_status: 'running' | 'done' | 'partial' | 'failed' | null
  last_error: string | null
  last_duration_ms: number | null
  last_job_ids: number[]
}

export async function listScheduledTasks(): Promise<ScheduledTask[]> {
  const res = await fetch(`${API_BASE}/system/scheduled-tasks`)
  return unwrap<ScheduledTask[]>(res)
}

export async function runScheduledTask(key: string): Promise<ScheduledTask> {
  const res = await fetch(`${API_BASE}/system/scheduled-tasks/${key}/run`, { method: 'POST' })
  return unwrap<ScheduledTask>(res)
}

export interface BackgroundSettings {
  activity_retention_days: number
  nightly_rescan_enabled: boolean
}

export async function getBackgroundSettings(): Promise<BackgroundSettings> {
  const res = await fetch(`${API_BASE}/settings/background`)
  return unwrap<BackgroundSettings>(res)
}

export async function updateBackgroundSettings(
  update: Partial<BackgroundSettings>,
): Promise<BackgroundSettings> {
  const res = await fetch(`${API_BASE}/settings/background`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  })
  return unwrap<BackgroundSettings>(res)
}

export interface NeedsAttentionItem {
  photo_id: number
  relative_path: string
  library_root: string | null
  stage: string | null
  error: string | null
  updated_at: string | null
  thumbnail_derivative_id: number | null
}

export async function listNeedsAttention(): Promise<NeedsAttentionItem[]> {
  const res = await fetch(`${API_BASE}/system/needs-attention`)
  return unwrap<NeedsAttentionItem[]>(res)
}
