// See src/api/client.ts for why this defaults to same-origin rather than a
// hardcoded absolute URL.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

/** Builds a fetchable URL for a library-relative path, served by the API's
 * `/media` static mount (see backend/api/main.py). */
export function mediaUrl(relativePath: string): string {
  return `${API_BASE_URL}/media/${relativePath}`
}

/** A zip of the original file for each given photo — GET with repeated query
 * params rather than a POST body, so this can be a plain `<a download>` link
 * (see backend/api/routers/photos.py::download_photos) instead of needing
 * JS blob-handling for a multi-file download. */
export function photosDownloadUrl(photoIds: string[]): string {
  const params = new URLSearchParams()
  for (const id of photoIds) params.append('photo_ids', id)
  return `${API_BASE_URL}/api/v1/photos/download?${params.toString()}`
}
