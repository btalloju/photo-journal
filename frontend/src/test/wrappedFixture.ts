import type { WrappedPhoto, YearWrapped } from '@/lib/wrapped'

export function makeWrappedPhoto(n: number, overrides: Partial<WrappedPhoto> = {}): WrappedPhoto {
  return {
    id: `photo-${n}`,
    short_code: `AA0${n}`,
    width: 800,
    height: 600,
    thumb_path: `t/${n}_thumb.jpg`,
    medium_path: `t/${n}_medium.jpg`,
    lqip_base64: null,
    rating: 9 - n / 10,
    title: `photo number ${n}`,
    quote: `Quote ${n}.`,
    ...overrides,
  }
}

export function makeWrapped(overrides: Partial<YearWrapped> = {}): YearWrapped {
  const hours = Array<number>(24).fill(0)
  hours[17] = 60
  hours[18] = 40
  hours[9] = 20
  return {
    year: 2026,
    in_progress: false,
    photo_count: 120,
    days_out: 9,
    undated_count: 0,
    months: Array.from({ length: 12 }, (_, i) => ({
      month: i + 1,
      photo_count: i === 9 ? 100 : i === 2 ? 20 : 0,
      rated_count: i === 9 ? 100 : i === 2 ? 20 : 0,
      average_rating: i === 9 ? 7.5 : i === 2 ? 6 : null,
    })),
    busiest_month: 10,
    longest_streak: 4,
    hours,
    weekdays: [0, 0, 0, 0, 0, 100, 20],
    gear: {
      camera: 'Fujifilm X-T5',
      lens: 'XF35mm',
      photo_count: 90,
      focal_length_mm: 35,
      aperture: 2,
    },
    top_tags: [
      { name: 'street', photo_count: 50 },
      { name: 'old-town', photo_count: 30 },
      { name: 'night', photo_count: 10 },
    ],
    average_rating: 7.1,
    previous_average_rating: 6.4,
    strongest_month: 10,
    top_photos: [1, 2, 3, 4, 5].map((n) => makeWrappedPhoto(n)),
    top_rating_count: 1,
    collage: [1, 2, 3].map((n) => makeWrappedPhoto(n)),
    ...overrides,
  }
}
