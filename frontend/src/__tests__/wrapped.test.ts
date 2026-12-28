import { describe, expect, it } from 'vitest'

import {
  buildFrames,
  cardText,
  gearCopy,
  growthCopy,
  photosPerFrame,
  rhythmCopy,
  topPhotoLabel,
  volumeCopy,
} from '@/lib/wrapped'
import { makeWrapped } from '@/test/wrappedFixture'

describe('buildFrames', () => {
  it('has all eight slides, counting the top five down to one', () => {
    const frames = buildFrames(makeWrapped())
    expect([...new Set(frames.map((f) => f.slide))]).toEqual([
      'opening', 'volume', 'rhythm', 'gear', 'themes', 'growth', 'top', 'finale',
    ])
    expect(frames.filter((f) => f.slide === 'top').map((f) => f.rank)).toEqual([4, 3, 2, 1, 0])
  })

  it('skips slides a nearly empty year cannot fill', () => {
    const frames = buildFrames(
      makeWrapped({
        photo_count: 1,
        gear: null,
        top_tags: [],
        top_photos: [],
        average_rating: null,
        previous_average_rating: null,
        months: makeWrapped().months.map((m) => ({ ...m, average_rating: null })),
      }),
    )
    expect(frames.map((f) => f.slide)).toEqual(['opening', 'volume', 'finale'])
  })
})

describe('growthCopy', () => {
  it('only says better when the rounded average rose', () => {
    expect(growthCopy(makeWrapped()).headline).toBe('Your photos got better')
    for (const previous of [7.12, 8, null]) {
      const copy = growthCopy(makeWrapped({ previous_average_rating: previous }))
      expect(copy.headline).not.toMatch(/better/i)
      expect(copy.lines.join(' ')).not.toMatch(/rose/)
    }
  })

  it('does not mention last year when there is none', () => {
    const copy = growthCopy(makeWrapped({ previous_average_rating: null }))
    expect(copy.lines).toEqual([
      'Your average rating was 7.1.',
      'October was your strongest month, averaging 7.5.',
    ])
  })
})

describe('copy', () => {
  it('uses singular wording for one photo', () => {
    const copy = volumeCopy(makeWrapped({ photo_count: 1, days_out: 1 }))
    expect(copy.headline).toBe('You took 1 photo')
    expect(copy.lines).toEqual(['You were out shooting on 1 day.'])
  })

  it('states the peak hours as a share and drops a one-day streak', () => {
    const copy = rhythmCopy(makeWrapped({ longest_streak: 1 }))
    expect(copy.headline).toBe('You chase the evening light')
    expect(copy.lines).toEqual([
      '83% of your photos were taken between 5\u00a0pm and 7\u00a0pm.',
      'Saturday was your favourite day.',
    ])
  })

  it('only claims wide open for a wide aperture', () => {
    const gear = makeWrapped().gear!
    expect(gearCopy(makeWrapped()).headline).toBe('You stayed wide open')
    expect(gearCopy(makeWrapped({ gear: { ...gear, aperture: 5.6 } })).headline).not.toMatch(/wide/)
    expect(gearCopy(makeWrapped({ gear: { ...gear, aperture: null } })).lines).toHaveLength(1)
  })

  it('calls a photo the best only when nothing ties with it', () => {
    expect(topPhotoLabel(makeWrapped(), 0)).toBe('Your best photo of the year')
    expect(topPhotoLabel(makeWrapped({ top_rating_count: 13 }), 0)).toBe(
      'One of 13 photos with your top rating',
    )
  })

  it('scales the frames to the busiest month', () => {
    expect(photosPerFrame(648)).toBe(36)
    expect(photosPerFrame(7)).toBe(1)
  })
})

describe('cardText', () => {
  it('leaves out tags, which can be place names', () => {
    const { title, lines } = cardText(makeWrapped({ in_progress: true }))
    expect(title).toBe('My 2026 in photos, so far')
    expect(lines).toEqual([
      '120 photos on 9 days',
      'Busiest in October',
      'Longest streak: 4 days',
      '35mm at f/2',
      'Average rating 7.1',
    ])
    expect(lines.join(' ')).not.toMatch(/old-town|street/)
  })
})
