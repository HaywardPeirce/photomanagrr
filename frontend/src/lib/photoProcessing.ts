import type { Photo } from '../api/client'

/** The server is still working on this photo (waiting for or mid-conversion). */
export function isPhotoProcessing(photo: Photo): boolean {
  return photo.processing_status === 'pending' || photo.processing_status === 'processing'
}
