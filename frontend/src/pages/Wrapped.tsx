import { ChevronLeft, ChevronRight, Pause, Play, X } from 'lucide-react'
import { useEffect, useState, type MouseEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { useWrappedYears, useYearWrapped } from '@/api/hooks/useWrapped'
import { Slide, SLIDE_COLORS } from '@/components/wrapped/slides'
import { cn } from '@/lib/utils'
import { buildFrames, type SlideKey, type YearWrapped } from '@/lib/wrapped'

const SLIDE_MS = 7000
const COUNTDOWN_MS = 4500

const SLIDE_NAMES: Record<SlideKey, string> = {
  opening: 'opening',
  volume: 'volume',
  rhythm: 'rhythm',
  gear: 'gear',
  themes: 'themes',
  growth: 'growth',
  top: 'top five',
  finale: 'finale',
}

const ICON_BUTTON =
  'rounded-full p-2 transition-colors hover:bg-current/15 disabled:opacity-40 [&_svg]:size-5'

const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

function Player({ wrapped, years }: { wrapped: YearWrapped; years: number[] }) {
  const navigate = useNavigate()
  const [index, setIndex] = useState(0)
  const [wantsPlay, setWantsPlay] = useState(() => !prefersReducedMotion())
  const frames = buildFrames(wrapped)
  const last = frames.length - 1
  const frame = frames[index]
  const playing = wantsPlay && index < last
  const slides = [...new Set(frames.map((f) => f.slide))]

  const move = (by: number) => setIndex((i) => Math.min(last, Math.max(0, i + by)))
  const jumpTo = (slide: SlideKey) => setIndex(frames.findIndex((f) => f.slide === slide))

  function togglePlay() {
    if (index === last) {
      setIndex(0)
      setWantsPlay(true)
    } else {
      setWantsPlay(!wantsPlay)
    }
  }

  function replay() {
    setIndex(0)
    setWantsPlay(!prefersReducedMotion())
  }

  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(
      () => setIndex((i) => i + 1),
      frame.slide === 'top' ? COUNTDOWN_MS : SLIDE_MS,
    )
    return () => clearTimeout(timer)
  }, [playing, index, frame.slide])

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as Element | null
      if (target instanceof HTMLSelectElement) return
      if (event.key === 'ArrowRight') setIndex((i) => Math.min(last, i + 1))
      else if (event.key === 'ArrowLeft') setIndex((i) => Math.max(0, i - 1))
      else if (event.key === 'Escape') navigate('/')
      // On a focused button, Space already presses that button.
      else if (event.key === ' ' && !(target instanceof HTMLButtonElement)) {
        event.preventDefault()
        setWantsPlay((p) => !p)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [last, navigate])

  function onStageClick(event: MouseEvent<HTMLDivElement>) {
    if ((event.target as Element).closest('button, a, select')) return
    move(event.clientX < window.innerWidth / 3 ? -1 : 1)
  }

  return (
    <div
      className={cn('relative h-dvh overflow-hidden', SLIDE_COLORS[frame.slide])}
      onClick={onStageClick}
    >
      <div
        className={cn(
          'absolute inset-x-0 top-0 z-10 px-4 pt-2 md:px-6',
          // Over the collage the controls need their own backing to stay readable.
          frame.slide === 'opening' && 'bg-wrapped-ink/75',
        )}
      >
        <div className="flex gap-1">
          {slides.map((slide, i) => (
            <button
              key={slide}
              type="button"
              aria-label={`Go to ${SLIDE_NAMES[slide]}`}
              aria-current={slide === frame.slide ? 'step' : undefined}
              onClick={() => jumpTo(slide)}
              className="flex h-6 flex-1 items-center"
            >
              <span
                className={cn(
                  'h-1 w-full rounded-full bg-current',
                  i > slides.indexOf(frame.slide) && 'opacity-30',
                )}
              />
            </button>
          ))}
        </div>
        <div className="flex items-center justify-end gap-1 pb-1">
          {years.length > 1 ? (
            <select
              aria-label="Year"
              value={wrapped.year}
              onChange={(e) => navigate(`/wrapped/${e.target.value}`)}
              className="mr-auto rounded-lg bg-transparent px-1 py-1 text-sm font-medium"
            >
              {years.map((year) => (
                <option key={year} value={year} className="bg-background text-foreground">
                  {year}
                </option>
              ))}
            </select>
          ) : null}
          <button type="button" aria-label="Back" className={ICON_BUTTON} disabled={index === 0} onClick={() => move(-1)}>
            <ChevronLeft />
          </button>
          <button type="button" aria-label={playing ? 'Pause' : 'Play'} className={ICON_BUTTON} onClick={togglePlay}>
            {playing ? <Pause /> : <Play />}
          </button>
          <button type="button" aria-label="Next" className={ICON_BUTTON} disabled={index === last} onClick={() => move(1)}>
            <ChevronRight />
          </button>
          <Link to="/" aria-label="Close" className={ICON_BUTTON}>
            <X />
          </Link>
        </div>
      </div>
      <div className="h-full overflow-y-auto" aria-live={playing ? 'off' : 'polite'}>
        <Slide
          wrapped={wrapped}
          frame={frame}
          onPickPhoto={(rank) => {
            setWantsPlay(false)
            setIndex(frames.findIndex((f) => f.rank === rank))
          }}
          onReplay={replay}
        />
      </div>
    </div>
  )
}

function Notice({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex h-dvh flex-col items-center justify-center gap-4 bg-wrapped-ink px-6 text-center text-wrapped-paper">
      <h1 className="font-serif text-3xl font-medium">{title}</h1>
      {children}
      <Link to="/" className="underline underline-offset-4">
        Back to your library
      </Link>
    </div>
  )
}

export function Wrapped() {
  const { year: yearParam } = useParams()
  const years = useWrappedYears()
  const year = yearParam ? Number(yearParam) : years.data?.[0]
  const wrapped = useYearWrapped(year)

  const yearExists = year != null && years.data?.includes(year)
  if (years.isError || (wrapped.isError && yearExists)) {
    return (
      <Notice title="Your year couldn’t be loaded">
        <p>Check that the Photo Journal server is running, then reload this page.</p>
      </Notice>
    )
  }
  if (!years.data) return <div className="h-dvh bg-wrapped-ink" />
  if (years.data.length === 0) {
    return (
      <Notice title="Nothing to wrap up yet">
        <p>Import some photos that have a capture date, then come back.</p>
      </Notice>
    )
  }
  if (wrapped.isError) {
    return (
      <Notice title={`No wrap-up for ${yearParam}`}>
        <Link to={`/wrapped/${years.data[0]}`} className="underline underline-offset-4">
          See {years.data[0]} instead
        </Link>
      </Notice>
    )
  }
  if (!wrapped.data) return <div className="h-dvh bg-wrapped-ink" />
  return <Player key={wrapped.data.year} wrapped={wrapped.data} years={years.data} />
}
