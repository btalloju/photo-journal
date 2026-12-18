import { Pencil } from 'lucide-react'
import { useState } from 'react'

import type { components } from '@/api/schema'
import { MarkdownRenderer } from '@/components/MarkdownRenderer'
import { useUpdatePostSection } from '@/api/hooks/usePosts'

type PhotoRead = components['schemas']['PhotoRead']

export function SectionEditor({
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
  photos?: PhotoRead[]
  /** Whether clicking the read view itself enters edit mode. Off for published
   * posts — otherwise selecting text to read/copy immediately drops into a
   * textarea and loses the selection. An explicit edit button is always
   * available regardless, so content stays editable either way. */
  clickToEdit?: boolean
  onPhotoClick?: (photo: PhotoRead) => void
}) {
  const [content, setContent] = useState(initialContent)
  const [editing, setEditing] = useState(false)
  const [syncedContent, setSyncedContent] = useState(initialContent)
  const mutation = useUpdatePostSection(postId)

  // Adjusting state during render (React's documented pattern for "reset on prop
  // change") instead of an effect — avoids the extra commit an effect would cause.
  if (initialContent !== syncedContent) {
    setSyncedContent(initialContent)
    setContent(initialContent)
  }

  const save = () => {
    setEditing(false)
    if (content === initialContent) return
    mutation.mutate({ sectionKey, content_markdown: content, mode: 'replace' })
  }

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
      ) : content ? (
        <div
          role={clickToEdit ? 'button' : undefined}
          tabIndex={clickToEdit ? 0 : undefined}
          onClick={clickToEdit ? () => setEditing(true) : undefined}
          onKeyDown={
            clickToEdit ? (event) => event.key === 'Enter' && setEditing(true) : undefined
          }
          className={
            clickToEdit
              ? '-m-3 cursor-text rounded-lg p-3 transition-colors hover:bg-muted/40'
              : undefined
          }
        >
          <MarkdownRenderer content={content} photos={photos} onPhotoClick={onPhotoClick} />
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setEditing(true)}
          className="prose-section -m-3 block rounded-lg p-3 text-left italic text-muted-foreground transition-colors hover:bg-muted/40"
        >
          Click to write…
        </button>
      )}
    </section>
  )
}
