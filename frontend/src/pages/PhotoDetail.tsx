import { Check, ChevronLeft, ChevronRight, Copy, Download, PanelRightClose, PanelRightOpen, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'

import { useDeletePhoto, usePhoto, useUpdatePhoto } from '@/api/hooks/usePhotos'
import { PhotoCritiquePanel } from '@/components/PhotoCritiquePanel'
import { mediaUrl } from '@/lib/media'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

function DeletePhotoButton({ photo, onDeleted }: { photo: PhotoRead; onDeleted: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const deletePhoto = useDeletePhoto()

  if (confirming) {
    return (
      <div className="flex items-center gap-2">
        <span className="font-sans text-xs text-muted-foreground">Delete permanently?</span>
        <button
          type="button"
          disabled={deletePhoto.isPending}
          onClick={() => deletePhoto.mutate(photo.id, { onSuccess: onDeleted })}
          className="rounded-full bg-destructive px-3 py-1.5 font-sans text-xs text-white transition-colors hover:bg-destructive/80"
        >
          {deletePhoto.isPending ? 'Deleting…' : 'Delete permanently'}
        </button>
        <button
          type="button"
          onClick={() => setConfirming(false)}
          className="rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          Cancel
        </button>
      </div>
    )
  }

  return (
    <button
      type="button"
      onClick={() => setConfirming(true)}
      className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:border-destructive hover:text-destructive"
    >
      <Trash2 className="size-3.5" />
      Delete
    </button>
  )
}

/** Copies the original file's host-machine path. Shows the path in a visible,
 * pre-selected input as the reliable fallback — `navigator.clipboard` and
 * `execCommand('copy')` can both silently no-op depending on browser/security
 * context, so letting the user manually Cmd/Ctrl+C the visible text always
 * works even if the automatic copy attempt doesn't land. */
function CopyPathButton({ path }: { path: string }) {
  const [copied, setCopied] = useState(false)
  const [open, setOpen] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const markCopied = () => {
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  const handleClick = () => {
    setOpen(true)
    const el = inputRef.current
    if (el) {
      el.focus()
      el.select()
    }
    if (navigator.clipboard) {
      navigator.clipboard.writeText(path).then(markCopied, () => {
        if (document.execCommand('copy')) markCopied()
      })
    } else if (document.execCommand('copy')) {
      markCopied()
    }
  }

  return (
    <div className="relative">
      <div
        className={`absolute right-0 top-full z-10 mt-2 w-80 max-w-[70vw] rounded-lg border border-border bg-background p-2 shadow-xl transition-opacity ${open ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
      >
        <input
          ref={inputRef}
          readOnly
          value={path}
          onClick={(event) => event.currentTarget.select()}
          className="w-full rounded bg-muted px-2 py-1.5 font-mono text-[11px] text-foreground outline-none"
        />
        <p className="mt-1.5 font-sans text-[11px] text-muted-foreground">
          {copied ? 'Copied — or select the text above and Cmd/Ctrl+C.' : 'Select the text above and Cmd/Ctrl+C.'}
        </p>
      </div>
      <button
        type="button"
        title={path}
        onClick={handleClick}
        className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:text-foreground"
      >
        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
        {copied ? 'Copied path' : 'Copy file path'}
      </button>
    </div>
  )
}

function RatingBar({ photo }: { photo: PhotoRead }) {
  const updatePhoto = useUpdatePhoto()
  const initial = photo.rating != null ? String(photo.rating) : ''
  const [value, setValue] = useState(initial)
  const [syncedValue, setSyncedValue] = useState(initial)

  if (initial !== syncedValue) {
    setSyncedValue(initial)
    setValue(initial)
  }

  const commit = () => {
    const trimmed = value.trim()
    const parsed = trimmed === '' ? null : Number(trimmed)
    if (parsed != null && (Number.isNaN(parsed) || parsed < 0 || parsed > 10)) {
      setValue(initial)
      return
    }
    if (parsed === photo.rating) return
    updatePhoto.mutate({ photoRef: photo.id, rating: parsed })
  }

  return (
    <div className="flex items-center gap-2">
      <label htmlFor="photo-rating" className="font-sans text-xs uppercase tracking-wide text-muted-foreground">
        Rating
      </label>
      <input
        id="photo-rating"
        type="number"
        min={0}
        max={10}
        step={0.5}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onBlur={commit}
        className="w-16 rounded-md border border-border bg-transparent px-2 py-1 text-right font-sans text-sm outline-none focus:border-accent"
      />
      <span className="font-sans text-sm text-muted-foreground">/10</span>
    </div>
  )
}

export function PhotoDetail() {
  const { photoRef } = useParams<{ photoRef: string }>()
  const location = useLocation()
  const navigate = useNavigate()
  const { data: photo, isLoading } = usePhoto(photoRef)
  const [collapsed, setCollapsed] = useState(false)

  const photoIds = (location.state as { photoIds?: string[] } | null)?.photoIds ?? null
  const currentIndex = photoIds && photoRef ? photoIds.indexOf(photoRef) : -1
  const prevId = photoIds && currentIndex > 0 ? photoIds[currentIndex - 1] : null
  const nextId =
    photoIds && currentIndex >= 0 && currentIndex < photoIds.length - 1
      ? photoIds[currentIndex + 1]
      : null

  const goTo = (id: string | null) => {
    if (!id) return
    // replace, not push — otherwise browsing prev/next piles up history
    // entries and "Back" only steps through photos instead of returning to
    // wherever the user came from (e.g. the post).
    navigate(`/photos/${id}`, { state: photoIds ? { photoIds } : undefined, replace: true })
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'ArrowRight') goTo(nextId)
      if (event.key === 'ArrowLeft') goTo(prevId)
      if (event.key === 'Escape') navigate(-1)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prevId, nextId])

  if (isLoading) {
    return (
      <p className="mx-auto max-w-6xl px-6 py-10 font-sans text-sm text-muted-foreground">Loading…</p>
    )
  }
  if (!photo) {
    return (
      <p className="mx-auto max-w-6xl px-6 py-10 font-sans text-sm text-muted-foreground">
        Photo not found.
      </p>
    )
  }

  return (
    <div className="flex h-[calc(100vh-65px)] flex-col">
      <header className="flex items-center justify-between gap-3 border-b border-border px-6 py-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="font-sans text-sm text-muted-foreground transition-colors hover:text-foreground"
          >
            ← Back
          </button>
          <span className="font-sans text-xs font-semibold uppercase tracking-wide text-foreground/70">
            {photo.short_code}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {photo.original_local_path ? <CopyPathButton path={photo.original_local_path} /> : null}
          {photo.storage_path ? (
            <a
              href={mediaUrl(photo.storage_path)}
              download
              className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 font-sans text-xs text-muted-foreground transition-colors hover:text-foreground"
            >
              <Download className="size-3.5" />
              Download original
            </a>
          ) : null}
          <DeletePhotoButton photo={photo} onDeleted={() => navigate('/')} />
          <button
            type="button"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? 'Show critique panel' : 'Hide critique panel'}
            className="rounded-full border border-border p-1.5 text-muted-foreground transition-colors hover:text-foreground"
          >
            {collapsed ? <PanelRightOpen className="size-4" /> : <PanelRightClose className="size-4" />}
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <div className="relative flex flex-1 items-center justify-center bg-secondary/20 p-6">
          {prevId ? (
            <button
              type="button"
              aria-label="Previous photo"
              onClick={() => goTo(prevId)}
              className="absolute left-4 top-1/2 -translate-y-1/2 rounded-full p-2 text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            >
              <ChevronLeft className="size-6" />
            </button>
          ) : null}
          {photo.medium_path ? (
            <img
              src={mediaUrl(photo.medium_path)}
              alt={photo.short_code}
              style={{ aspectRatio: `${photo.width} / ${photo.height}` }}
              className="max-h-full max-w-full object-contain"
            />
          ) : null}
          {nextId ? (
            <button
              type="button"
              aria-label="Next photo"
              onClick={() => goTo(nextId)}
              className="absolute right-4 top-1/2 -translate-y-1/2 rounded-full p-2 text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            >
              <ChevronRight className="size-6" />
            </button>
          ) : null}
        </div>

        {!collapsed ? (
          <aside className="w-96 shrink-0 overflow-y-auto border-l border-border">
            <PhotoCritiquePanel photo={photo} />
          </aside>
        ) : null}
      </div>

      <footer className="border-t border-border px-6 py-3">
        <RatingBar photo={photo} />
      </footer>
    </div>
  )
}
