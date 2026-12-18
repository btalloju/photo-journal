import { describe, expect, it } from 'vitest'

import { photosDownloadUrl } from '@/lib/media'

describe('photosDownloadUrl', () => {
  it('builds a query string with one photo_ids entry per id', () => {
    const url = photosDownloadUrl(['id-1', 'id-2'])

    expect(url).toBe('/api/v1/photos/download?photo_ids=id-1&photo_ids=id-2')
  })

  it('handles a single id', () => {
    expect(photosDownloadUrl(['only-one'])).toBe('/api/v1/photos/download?photo_ids=only-one')
  })
})
