import { Star } from 'lucide-react'
import type { MouseEvent } from 'react'

import { LazyImage } from '@/components/LazyImage'
import { mediaUrl } from '@/lib/media'
import { cn } from '@/lib/utils'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

function formatDate(iso: string | null): string | null {
  if (!iso) return null
  return new Date(iso).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export function PhotoCard({
  photo,
  onClick,
  selected,
  derivative = 'thumb',
}: {
  photo: PhotoRead
  /** Receives the click event (not just a bare callback) so callers can read
   * `event.shiftKey` for range-select in the Library grid's selection mode. */
  onClick?: (event: MouseEvent<HTMLButtonElement>) => void
  /** Undefined = selection mode is off, this card behaves like a plain link.
   * true/false = selection mode is on; shows a checkmark overlay accordingly. */
  selected?: boolean
  /** thumb (480px long edge) is sized for dense grids like the Library page.
   * Use medium (1600px) where tiles render bigger than that — e.g. the post
   * editor's photo strip — or thumb visibly upscales on any retina display. */
  derivative?: 'thumb' | 'medium'
}) {
  const takenAt = formatDate(photo.taken_at ?? null)
  const selectable = selected !== undefined
  const imagePath = derivative === 'medium' ? photo.medium_path : photo.thumb_path

  return (
    <button type="button" onClick={onClick} className="group block text-left">
      <div
        className={cn(
          'relative overflow-hidden rounded-xl transition-lift group-hover:-translate-y-1 group-hover:shadow-[0_24px_48px_-20px_rgba(26,26,26,0.35)]',
          selectable && 'ring-offset-2 ring-offset-background',
          selected && 'ring-2 ring-accent',
        )}
      >
        <LazyImage
          src={imagePath ? mediaUrl(imagePath) : null}
          lqip={photo.lqip_base64}
          alt=""
          aspectRatio={`${photo.width} / ${photo.height}`}
        />
        {selectable ? (
          <div
            className={cn(
              'absolute top-2 right-2 flex size-6 items-center justify-center rounded-full border-2 text-xs font-bold',
              selected
                ? 'border-accent bg-accent text-accent-foreground'
                : 'border-white/80 bg-black/20 text-transparent',
            )}
          >
            ✓
          </div>
        ) : null}
        {photo.rating != null ? (
          <div className="absolute bottom-2 left-2 flex items-center gap-0.5 rounded-full bg-black/60 px-1.5 py-0.5 font-sans text-[10px] font-medium text-white/90">
            <Star className="size-2.5 fill-current" />
            {photo.rating}
          </div>
        ) : null}
      </div>
      <div className="mt-2 flex items-center gap-2 font-sans text-xs uppercase tracking-wide text-muted-foreground">
        <span className="font-semibold text-foreground/70">{photo.short_code}</span>
        {takenAt ? <span>· {takenAt}</span> : null}
      </div>
    </button>
  )
}
