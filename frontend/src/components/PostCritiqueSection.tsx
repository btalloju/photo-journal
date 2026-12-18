import { Pencil } from 'lucide-react'
import { useState } from 'react'

import { useUpdatePostSection } from '@/api/hooks/usePosts'
import { LazyImage } from '@/components/LazyImage'
import { MarkdownRenderer } from '@/components/MarkdownRenderer'
import { mediaUrl } from '@/lib/media'
import { splitCritiqueFrame } from '@/lib/postCritique'
import { cn } from '@/lib/utils'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

/** One photo's write-up, read directly from `photo.critique_markdown` /
 * `critique_title` — never from the post section's own content, since that
 * no longer holds per-photo text (see the design spec). Always read-only
 * here; editing a photo's critique happens on its own detail page. */
function PhotoCritiqueBlock({
  photo,
  onPhotoClick,
}: {
  photo: PhotoRead
  onPhotoClick?: (photo: PhotoRead) => void
}) {
  if (!photo.critique_markdown) return null

  return (
    <div className="mb-10 flex flex-col items-start gap-6 sm:flex-row">
      <div
        role={onPhotoClick ? 'button' : undefined}
        tabIndex={onPhotoClick ? 0 : undefined}
        onClick={() => onPhotoClick?.(photo)}
        className={cn(
          'w-full shrink-0 overflow-hidden rounded-lg border border-border sm:sticky sm:top-6 sm:w-[26rem]',
          onPhotoClick && 'cursor-pointer',
        )}
      >
        <LazyImage
          src={photo.medium_path ? mediaUrl(photo.medium_path) : null}
          lqip={photo.lqip_base64}
          alt={photo.short_code}
          aspectRatio={`${photo.width} / ${photo.height}`}
        />
      </div>
      <div className="min-w-0 flex-1">
        <h3 className="mb-3 font-serif text-xl text-foreground">
          {photo.short_code}
          {photo.critique_title ? ` — ${photo.critique_title}` : ''}
        </h3>
        <MarkdownRenderer content={photo.critique_markdown} />
      </div>
    </div>
  )
}

export function PostCritiqueSection({
  postId,
  sectionKey,
  label,
  initialContent,
  photos,
  clickToEdit = true,
  onPhotoClick,
}: {
  postId: string
  sectionKey: string
  label: string
  initialContent: string
  photos: PhotoRead[]
  clickToEdit?: boolean
  onPhotoClick?: (photo: PhotoRead) => void
}) {
  const [content, setContent] = useState(initialContent)
  const [editing, setEditing] = useState(false)
  const [syncedContent, setSyncedContent] = useState(initialContent)
  const mutation = useUpdatePostSection(postId)

  if (initialContent !== syncedContent) {
    setSyncedContent(initialContent)
    setContent(initialContent)
  }

  const save = () => {
    setEditing(false)
    if (content === initialContent) return
    mutation.mutate({ sectionKey, content_markdown: content, mode: 'replace' })
  }

  const { intro, wrapup } = splitCritiqueFrame(content)
  const hasAnyCritique = photos.some((p) => p.critique_markdown)

  return (
    <section className="group/section mb-12">
      <div className="mb-3 flex items-center gap-2">
        <h3 className="eyebrow">{label}</h3>
        {!editing ? (
          <button
            type="button"
            onClick={() => setEditing(true)}
            aria-label={`Edit ${label}`}
            className="text-muted-foreground opacity-0 transition-opacity hover:text-accent group-hover/section:opacity-100"
          >
            <Pencil className="size-3.5" />
          </button>
        ) : null}
      </div>

      {editing ? (
        <textarea
          autoFocus
          rows={6}
          value={content}
          onChange={(event) => setContent(event.target.value)}
          onBlur={save}
          className="prose-section -m-3 w-[calc(100%+1.5rem)] resize-y rounded-lg border border-border bg-transparent p-3 outline-none focus:border-accent"
        />
      ) : (
        <>
          {intro ? (
            <div
              role={clickToEdit ? 'button' : undefined}
              tabIndex={clickToEdit ? 0 : undefined}
              onClick={clickToEdit ? () => setEditing(true) : undefined}
              onKeyDown={
                clickToEdit ? (event) => event.key === 'Enter' && setEditing(true) : undefined
              }
              className={
                clickToEdit
                  ? '-m-3 mb-6 cursor-text rounded-lg p-3 transition-colors hover:bg-muted/40'
                  : 'mb-6'
              }
            >
              <MarkdownRenderer content={intro} />
            </div>
          ) : !hasAnyCritique ? (
            <button
              type="button"
              onClick={() => setEditing(true)}
              className="prose-section -m-3 block rounded-lg p-3 text-left italic text-muted-foreground transition-colors hover:bg-muted/40"
            >
              Click to write…
            </button>
          ) : null}

          {photos.map((photo) => (
            <PhotoCritiqueBlock key={photo.id} photo={photo} onPhotoClick={onPhotoClick} />
          ))}

          {wrapup ? <MarkdownRenderer content={wrapup} /> : null}
        </>
      )}
    </section>
  )
}
