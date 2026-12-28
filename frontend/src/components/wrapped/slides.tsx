import { useEffect, useRef, useState, type ReactNode } from 'react'

import { LazyImage } from '@/components/LazyImage'
import { HourDial, LensOpening, MonthStacks, RatingLine } from '@/components/wrapped/charts'
import { mediaUrl } from '@/lib/media'
import { cn } from '@/lib/utils'
import {
  cardText,
  formatRating,
  gearCopy,
  growthCopy,
  openingTitle,
  photoTitle,
  rhythmCopy,
  topPhotoLabel,
  volumeCopy,
  type Copy,
  type Frame,
  type SlideKey,
  type WrappedPhoto,
  type YearWrapped,
} from '@/lib/wrapped'
import { CARD_HEIGHT, CARD_WIDTH, drawWrappedCard, saveCanvas } from '@/lib/wrappedCard'

// eslint-disable-next-line react-refresh/only-export-components
export const SLIDE_COLORS: Record<SlideKey, string> = {
  opening: 'bg-wrapped-ink text-wrapped-paper',
  volume: 'bg-wrapped-terracotta text-wrapped-paper',
  rhythm: 'bg-wrapped-ochre text-wrapped-ink',
  gear: 'bg-wrapped-pine text-wrapped-paper',
  themes: 'bg-wrapped-ink text-wrapped-paper',
  growth: 'bg-wrapped-paper text-wrapped-ink',
  top: 'bg-wrapped-ink text-wrapped-paper',
  finale: 'bg-wrapped-terracotta text-wrapped-paper',
}

const HEADLINE = 'font-serif text-4xl leading-[1.08] font-medium text-balance md:text-6xl'

function thumb(photo: WrappedPhoto): string | null {
  const path = photo.thumb_path ?? photo.medium_path
  return path ? mediaUrl(path) : null
}

function medium(photo: WrappedPhoto | undefined): string | null {
  const path = photo?.medium_path ?? photo?.thumb_path
  return path ? mediaUrl(path) : null
}

function Split({ copy, children }: { copy: Copy; children?: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-full max-w-6xl flex-col justify-center gap-10 px-6 py-24 md:flex-row md:items-center md:gap-16 md:px-12">
      <div className="md:flex-1">
        <h1 className={HEADLINE}>{copy.headline}</h1>
        {copy.lines.map((line) => (
          <p key={line} className="mt-4 max-w-[34ch] text-lg md:text-xl">
            {line}
          </p>
        ))}
      </div>
      {children ? <div className="w-full max-w-md md:flex-1">{children}</div> : null}
    </div>
  )
}

function Opening({ wrapped }: { wrapped: YearWrapped }) {
  const { collage, undated_count: undated } = wrapped
  const size = collage.length >= 15 ? 15 : collage.length >= 6 ? 6 : 1
  return (
    <div className="relative h-full">
      <div
        className={cn(
          'grid h-full auto-rows-fr gap-1',
          size === 15 && 'grid-cols-3 md:grid-cols-5',
          size === 6 && 'grid-cols-2 md:grid-cols-3',
        )}
      >
        {collage.slice(0, size).map((photo) => (
          <LazyImage
            key={photo.id}
            src={size === 1 ? medium(photo) : thumb(photo)}
            lqip={photo.lqip_base64}
            alt=""
            className="h-full w-full bg-wrapped-ink"
          />
        ))}
      </div>
      <div className="absolute bottom-0 left-0 max-w-[85%] bg-wrapped-ink px-6 py-8 md:px-12 md:py-10">
        <h1 className={HEADLINE}>{openingTitle(wrapped)}</h1>
        {undated > 0 ? (
          <p className="mt-4 max-w-[44ch] text-sm">
            {undated === 1
              ? '1 photo has no date, so it isn’t counted in any year.'
              : `${undated.toLocaleString('en')} photos have no date, so they aren’t counted in any year.`}
          </p>
        ) : null}
      </div>
    </div>
  )
}

function Themes({ wrapped }: { wrapped: YearWrapped }) {
  const most = wrapped.top_tags[0].photo_count
  return (
    <div className="mx-auto flex min-h-full max-w-6xl flex-col justify-center px-6 py-24 md:px-12">
      <h1 className="mb-6 font-sans text-lg md:text-xl">What you kept coming back to</h1>
      <ol>
        {wrapped.top_tags.map((tag) => {
          const scale = 0.4 + 0.6 * (tag.photo_count / most)
          return (
            <li key={tag.name} className="flex flex-wrap items-baseline gap-x-4">
              <span
                className="font-serif leading-[1.15] font-medium break-words"
                style={{ fontSize: `clamp(1.5rem, ${scale * 11}vmin, 7rem)` }}
              >
                {tag.name}
              </span>
              <span className="text-wrapped-ochre">
                {tag.photo_count.toLocaleString('en')} {tag.photo_count === 1 ? 'photo' : 'photos'}
              </span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

function TopPhoto({
  wrapped,
  rank,
  onPick,
}: {
  wrapped: YearWrapped
  rank: number
  onPick: (rank: number) => void
}) {
  const photo = wrapped.top_photos[rank]
  const src = medium(photo)
  return (
    <div className="mx-auto flex min-h-full max-w-7xl flex-col gap-6 px-6 pt-24 pb-10 md:h-full md:flex-row md:gap-12 md:px-12">
      <div className="h-[38dvh] shrink-0 md:h-auto md:min-h-0 md:flex-[1.6] md:shrink">
        {src ? (
          <img
            key={photo.id}
            src={src}
            alt={photoTitle(photo)}
            className="h-full w-full object-contain"
          />
        ) : null}
      </div>
      <div className="flex flex-col justify-center gap-8 md:flex-1">
        <div>
          <p>{topPhotoLabel(wrapped, rank)}</p>
          <h1 className="mt-2 font-serif text-3xl leading-tight font-medium text-balance md:text-4xl">
            {photoTitle(photo)}
          </h1>
          <p className="mt-3">Rated {formatRating(photo.rating!)}</p>
          {photo.quote ? (
            <blockquote className="mt-5 max-w-[44ch] font-serif text-lg leading-relaxed md:text-xl">
              “{photo.quote}”
            </blockquote>
          ) : null}
        </div>
        <div className="flex gap-2">
          {wrapped.top_photos
            .map((other, i) => ({ other, i }))
            .reverse()
            .map(({ other, i }) => (
              <button
                key={other.id}
                type="button"
                onClick={() => onPick(i)}
                aria-label={`Show photo ${i + 1} of ${wrapped.top_photos.length}`}
                aria-pressed={i === rank}
                className={cn(
                  'h-14 max-w-20 flex-1 overflow-hidden rounded border-2 border-wrapped-paper/30 font-serif',
                  i === rank && 'border-wrapped-ochre',
                )}
              >
                {/* Photos still to come stay hidden, so the countdown keeps its surprise. */}
                {i >= rank ? (
                  <LazyImage src={thumb(other)} lqip={other.lqip_base64} alt="" className="h-full" />
                ) : (
                  i + 1
                )}
              </button>
            ))}
        </div>
      </div>
    </div>
  )
}

function Finale({ wrapped, onReplay }: { wrapped: YearWrapped; onReplay: () => void }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [ready, setReady] = useState(false)
  const [message, setMessage] = useState('')
  const card = cardText(wrapped)

  useEffect(() => {
    let current = true
    const photoUrl = medium(wrapped.top_photos[0] ?? wrapped.collage[0])
    drawWrappedCard(canvasRef.current!, { ...cardText(wrapped), photoUrl }).then(
      () => current && setReady(true),
      () => current && setMessage('The card couldn’t be drawn in this browser.'),
    )
    return () => {
      current = false
    }
  }, [wrapped])

  async function save() {
    try {
      await saveCanvas(canvasRef.current!, `wrapped-${wrapped.year}.png`)
      setMessage('Saved to your downloads.')
    } catch {
      setMessage('The picture couldn’t be saved. Reload the page and try again.')
    }
  }

  const button =
    'rounded-lg border border-current px-5 py-2.5 font-medium transition-colors hover:bg-wrapped-paper hover:text-wrapped-ink disabled:opacity-50'
  return (
    <div className="mx-auto flex min-h-full max-w-5xl flex-col items-center justify-center gap-10 px-6 py-20 md:flex-row md:gap-20 md:px-12">
      <canvas
        ref={canvasRef}
        width={CARD_WIDTH}
        height={CARD_HEIGHT}
        role="img"
        aria-label={`Summary card: ${[card.title, ...card.lines].join('. ')}`}
        className="h-[50dvh] w-auto md:h-[min(70dvh,680px)] rounded bg-wrapped-paper"
      />
      <div>
        <h1 className={HEADLINE}>
          {wrapped.in_progress ? 'That’s your year so far' : 'That was your year'}
        </h1>
        <p className="mt-4 text-lg">Keep this card, or share it yourself.</p>
        <div className="mt-8 flex gap-3">
          <button type="button" className={button} onClick={save} disabled={!ready}>
            Save image
          </button>
          <button type="button" className={button} onClick={onReplay}>
            Replay
          </button>
        </div>
        <p aria-live="polite" className="mt-4 min-h-6 text-sm">
          {message}
        </p>
      </div>
    </div>
  )
}

export function Slide({
  wrapped,
  frame,
  onPickPhoto,
  onReplay,
}: {
  wrapped: YearWrapped
  frame: Frame
  onPickPhoto: (rank: number) => void
  onReplay: () => void
}) {
  switch (frame.slide) {
    case 'opening':
      return <Opening wrapped={wrapped} />
    case 'volume':
      return (
        <Split copy={volumeCopy(wrapped)}>
          <MonthStacks wrapped={wrapped} />
        </Split>
      )
    case 'rhythm':
      return (
        <Split copy={rhythmCopy(wrapped)}>
          <HourDial hours={wrapped.hours} />
        </Split>
      )
    case 'gear':
      return (
        <Split copy={gearCopy(wrapped)}>
          {wrapped.gear?.aperture ? <LensOpening aperture={wrapped.gear.aperture} /> : null}
        </Split>
      )
    case 'themes':
      return <Themes wrapped={wrapped} />
    case 'growth':
      return (
        <Split copy={growthCopy(wrapped)}>
          <RatingLine wrapped={wrapped} />
        </Split>
      )
    case 'top':
      return <TopPhoto wrapped={wrapped} rank={frame.rank!} onPick={onPickPhoto} />
    case 'finale':
      return <Finale wrapped={wrapped} onReplay={onReplay} />
  }
}
