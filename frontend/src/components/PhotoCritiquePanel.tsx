import { X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useAddPhotoTags, useRemovePhotoTag } from '@/api/hooks/useTags'
import { useUpdatePhoto } from '@/api/hooks/usePhotos'
import { MarkdownRenderer } from '@/components/MarkdownRenderer'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

/** Edit-in-place critique text, mirroring SectionEditor's interaction pattern
 * (click to edit, save on blur) but bound to Photo.critique_markdown via
 * useUpdatePhoto rather than a Post section. */
function CritiqueEditor({ photo }: { photo: PhotoRead }) {
  const initial = photo.critique_markdown ?? ''
  const [content, setContent] = useState(initial)
  const [editing, setEditing] = useState(false)
  const [syncedContent, setSyncedContent] = useState(initial)
  const updatePhoto = useUpdatePhoto()

  if (initial !== syncedContent) {
    setSyncedContent(initial)
    setContent(initial)
  }

  const save = () => {
    setEditing(false)
    if (content === initial) return
    updatePhoto.mutate({ photoRef: photo.id, critique_markdown: content })
  }

  if (editing) {
    return (
      <textarea
        autoFocus
        rows={10}
        aria-label="Critique"
        value={content}
        onChange={(event) => setContent(event.target.value)}
        onBlur={save}
        className="prose-section -m-3 w-[calc(100%+1.5rem)] resize-y rounded-lg border border-border bg-transparent p-3 outline-none focus:border-accent"
      />
    )
  }

  if (content) {
    return (
      <div
        role="button"
        tabIndex={0}
        onClick={() => setEditing(true)}
        onKeyDown={(event) => event.key === 'Enter' && setEditing(true)}
        className="-m-3 cursor-text rounded-lg p-3 transition-colors hover:bg-muted/40"
      >
        <MarkdownRenderer content={content} />
      </div>
    )
  }

  return (
    <button
      type="button"
      onClick={() => setEditing(true)}
      className="prose-section -m-3 block rounded-lg p-3 text-left italic text-muted-foreground transition-colors hover:bg-muted/40"
    >
      Click to write a critique…
    </button>
  )
}

function TagEditor({ photo }: { photo: PhotoRead }) {
  const [value, setValue] = useState('')
  const addTags = useAddPhotoTags(photo.id)
  const removeTag = useRemovePhotoTag(photo.id)

  const submit = () => {
    const trimmed = value.trim()
    if (!trimmed) return
    addTags.mutate([trimmed], { onSuccess: () => setValue('') })
  }

  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-1.5">
        {photo.tags.map((tag) => (
          <span
            key={tag}
            className="inline-flex items-center gap-1 rounded-full border border-border bg-secondary px-2.5 py-0.5 font-sans text-[0.6875rem] font-medium uppercase tracking-wide text-muted-foreground"
          >
            #{tag}
            <button
              type="button"
              aria-label={`Remove ${tag}`}
              onClick={() => removeTag.mutate(tag)}
              className="text-muted-foreground/70 hover:text-foreground"
            >
              <X className="size-3" />
            </button>
          </span>
        ))}
      </div>
      <input
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault()
            submit()
          }
        }}
        placeholder="Add a tag…"
        className="w-full rounded-md border border-border bg-transparent px-2.5 py-1.5 font-sans text-xs outline-none focus:border-accent"
      />
    </div>
  )
}

export function PhotoCritiquePanel({ photo }: { photo: PhotoRead }) {
  return (
    <div className="flex flex-col gap-8 p-6">
      <section>
        <h3 className="eyebrow mb-3">Critique</h3>
        <CritiqueEditor photo={photo} />
      </section>

      <section>
        <h3 className="eyebrow mb-3">Tags</h3>
        <TagEditor photo={photo} />
      </section>

      {photo.posts.length > 0 ? (
        <section>
          <h3 className="eyebrow mb-3">In posts</h3>
          <div className="flex flex-col gap-1.5">
            {photo.posts.map((post) => (
              <Link
                key={post.id}
                to={`/posts/${post.id}`}
                className="font-sans text-sm text-accent hover:underline"
              >
                {post.title}
              </Link>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  )
}
