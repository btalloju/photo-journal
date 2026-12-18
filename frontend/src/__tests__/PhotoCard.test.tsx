import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { PhotoCard } from '@/components/PhotoCard'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

function makePhoto(overrides: Partial<PhotoRead> = {}): PhotoRead {
  return {
    id: '11111111-1111-1111-1111-111111111111',
    source_type: 'local',
    source_ref: 'inbox/a.jpg',
    storage_path: 'ab/abc.jpg',
    checksum_sha256: 'a'.repeat(64),
    mime_type: 'image/jpeg',
    width: 800,
    height: 600,
    taken_at: '2026-01-15T10:00:00Z',
    camera_make: null,
    camera_model: null,
    lens: null,
    focal_length_mm: null,
    aperture: null,
    shutter_speed: null,
    iso: null,
    gps_lat: null,
    gps_lng: null,
    rating: null,
    short_code: 'A1B2',
    thumb_path: 'ab/abc_thumb.jpg',
    medium_path: 'ab/abc_medium.jpg',
    lqip_base64: null,
    imported_at: '2026-01-15T10:00:00Z',
    created_at: '2026-01-15T10:00:00Z',
    updated_at: '2026-01-15T10:00:00Z',
    tags: [],
    posts: [],
    ...overrides,
  }
}

describe('PhotoCard', () => {
  it('shows the short code and formatted date', () => {
    render(<PhotoCard photo={makePhoto()} />)
    expect(screen.getByText('A1B2')).toBeInTheDocument()
    // Locale-agnostic: date formatting varies by environment locale (e.g. "Jan
    // 15, 2026" vs "15 Jan 2026"), so just check the pieces are present.
    expect(screen.getByText(/2026/)).toBeInTheDocument()
    expect(screen.getByText(/15/)).toBeInTheDocument()
  })

  it('calls onClick when clicked', async () => {
    const onClick = vi.fn()
    render(<PhotoCard photo={makePhoto()} onClick={onClick} />)
    await userEvent.click(screen.getByRole('button'))
    expect(onClick).toHaveBeenCalledOnce()
  })
})
