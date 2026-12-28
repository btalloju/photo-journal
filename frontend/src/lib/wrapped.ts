import type { components } from '@/api/schema'

export type YearWrapped = components['schemas']['YearWrapped']
export type WrappedPhoto = components['schemas']['WrappedPhoto']

export type SlideKey =
  | 'opening'
  | 'volume'
  | 'rhythm'
  | 'gear'
  | 'themes'
  | 'growth'
  | 'top'
  | 'finale'

/** One stop in the story. The top five is several frames of one slide, so
 * next, back and autoplay all walk the same flat list. */
export interface Frame {
  slide: SlideKey
  /** Index into top_photos, 0 = highest rated. Only on 'top' frames. */
  rank?: number
}

export interface Copy {
  headline: string
  lines: string[]
}

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const MAX_STACK = 18

export const monthName = (month: number) => MONTHS[month - 1]
export const formatRating = (rating: number) => rating.toFixed(1)
const count = (n: number, noun: string) => `${n.toLocaleString('en')} ${noun}${n === 1 ? '' : 's'}`
const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

function clock(hour: number): string {
  if (hour % 24 === 0) return 'midnight'
  if (hour === 12) return 'noon'
  // Non-breaking space, so "5" and "pm" stay on one line.
  return `${hour % 12}\u00a0${hour < 12 ? 'am' : 'pm'}`
}

export function buildFrames(w: YearWrapped): Frame[] {
  const ratedMonths = w.months.filter((m) => m.average_rating != null).length
  const hasGrowth =
    w.average_rating != null && (ratedMonths >= 2 || w.previous_average_rating != null)
  const frames: Frame[] = [{ slide: 'opening' }, { slide: 'volume' }]
  if (w.photo_count >= 10) frames.push({ slide: 'rhythm' })
  if (w.gear) frames.push({ slide: 'gear' })
  if (w.top_tags.length >= 3) frames.push({ slide: 'themes' })
  if (hasGrowth) frames.push({ slide: 'growth' })
  for (let rank = w.top_photos.length - 1; rank >= 0; rank--) frames.push({ slide: 'top', rank })
  frames.push({ slide: 'finale' })
  return frames
}

export function openingTitle(w: YearWrapped, whose: 'Your' | 'My' = 'Your'): string {
  return `${whose} ${w.year} in photos${w.in_progress ? ', so far' : ''}`
}

export function volumeCopy(w: YearWrapped): Copy {
  const lines = [`You were out shooting on ${count(w.days_out, 'day')}.`]
  const busiest = w.months[w.busiest_month - 1].photo_count
  if (busiest < w.photo_count) {
    lines.push(
      `${monthName(w.busiest_month)} was your busiest month, with ${busiest.toLocaleString('en')}.`,
    )
  }
  return { headline: `You took ${count(w.photo_count, 'photo')}`, lines }
}

export function photosPerFrame(busiest: number): number {
  return Math.max(1, Math.ceil(busiest / MAX_STACK))
}

/** Start of the busiest two-hour stretch. */
export function peakHour(hours: number[]): number {
  let best = 0
  for (let h = 1; h < 23; h++) {
    if (hours[h] + hours[h + 1] > hours[best] + hours[best + 1]) best = h
  }
  return best
}

export function rhythmCopy(w: YearWrapped): Copy {
  const start = peakHour(w.hours)
  const share = Math.round(((w.hours[start] + w.hours[start + 1]) / w.photo_count) * 100)
  let headline = 'You come alive after dark'
  if (start >= 5 && start < 10) headline = 'You’re out with the morning light'
  else if (start >= 10 && start < 16) headline = 'You shoot in the middle of the day'
  else if (start >= 16 && start < 20) headline = 'You chase the evening light'
  const favourite = WEEKDAYS[w.weekdays.indexOf(Math.max(...w.weekdays))]
  const lines = [
    `${share}% of your photos were taken between ${clock(start)} and ${clock(start + 2)}.`,
    `${favourite} was your favourite day.`,
  ]
  if (w.longest_streak > 1) lines.push(`Your longest run was ${w.longest_streak} days in a row.`)
  return { headline, lines }
}

export function gearSetting(w: YearWrapped): string | null {
  const gear = w.gear
  if (gear?.focal_length_mm == null || gear.aperture == null) return null
  return `${gear.focal_length_mm}mm at f/${gear.aperture}`
}

export function gearCopy(w: YearWrapped): Copy {
  const gear = w.gear!
  const kit = gear.lens ? `${gear.camera} with the ${gear.lens}` : gear.camera
  const share = Math.round((gear.photo_count / w.photo_count) * 100)
  const lines = [`${kit} took ${share}% of your photos.`]
  const setting = gearSetting(w)
  if (setting) lines.push(`Your go-to setting was ${setting}.`)
  let headline = 'You found your setup'
  if (setting && gear.aperture! <= 2.8) headline = 'You stayed wide open'
  else if (setting && gear.aperture! >= 8) headline = 'You kept it sharp front to back'
  return { headline, lines }
}

export function growthCopy(w: YearWrapped): Copy {
  const current = formatRating(w.average_rating!)
  const previous =
    w.previous_average_rating != null ? formatRating(w.previous_average_rating) : null
  let headline = 'How your ratings moved'
  let line = `Your average rating was ${current}.`
  // Compare what is shown, so it never says "rose from 6.4 to 6.4".
  if (previous != null && Number(current) > Number(previous)) {
    headline = 'Your photos got better'
    line = `Your average rating rose from ${previous} last year to ${current} this year.`
  } else if (previous === current) {
    headline = 'You held your level'
    line = `Your average rating was ${current}, the same as last year.`
  } else if (previous != null) {
    line = `Your average rating was ${current}, against ${previous} last year.`
  }
  const lines = [line]
  if (w.strongest_month != null) {
    const average = w.months[w.strongest_month - 1].average_rating!
    lines.push(
      `${monthName(w.strongest_month)} was your strongest month, averaging ${formatRating(average)}.`,
    )
  }
  return { headline, lines }
}

export function photoTitle(photo: WrappedPhoto): string {
  return photo.title ? capitalize(photo.title) : `Photo ${photo.short_code}`
}

export function topPhotoLabel(w: YearWrapped, rank: number): string {
  if (rank > 0) return `Number ${rank + 1} of your top ${w.top_photos.length}`
  return w.top_rating_count > 1
    ? `One of ${w.top_rating_count} photos with your top rating`
    : 'Your best photo of the year'
}

/** The words on the card people save and may post. No tags and no photo titles:
 * either can name a place, and the card promises not to give away location. */
export function cardText(w: YearWrapped): { title: string; lines: string[] } {
  const lines = [`${count(w.photo_count, 'photo')} on ${count(w.days_out, 'day')}`]
  if (w.photo_count > 1) lines.push(`Busiest in ${monthName(w.busiest_month)}`)
  if (w.longest_streak > 1) lines.push(`Longest streak: ${w.longest_streak} days`)
  const setting = gearSetting(w)
  if (setting) lines.push(setting)
  if (w.average_rating != null) lines.push(`Average rating ${formatRating(w.average_rating)}`)
  return { title: openingTitle(w, 'My'), lines }
}
