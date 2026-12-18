import { useEffect, useRef, useState } from 'react'
import type { MouseEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'

import { useAddPhotosToAnyPost, usePosts } from '@/api/hooks/usePosts'
import { useDeletePhoto, useImportInbox, useInfinitePhotos } from '@/api/hooks/usePhotos'
import { LabeledDropdown } from '@/components/LabeledDropdown'
import { NewPostDialog } from '@/components/NewPostDialog'
import { PhotoCard } from '@/components/PhotoCard'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { photosDownloadUrl } from '@/lib/media'
import { cn } from '@/lib/utils'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

type FilterKey = 'all' | 'untagged' | 'no_post'
type ViewKey = 'photos' | 'journal'
type PhotoSort =
  | 'imported_desc'
  | 'imported_asc'
  | 'taken_desc'
  | 'taken_asc'
  | 'rating_desc'
  | 'rating_asc'

const SORT_LABELS: Record<PhotoSort, string> = {
  imported_desc: 'Newest imported',
  imported_asc: 'Oldest imported',
  taken_desc: 'Date taken (newest)',
  taken_asc: 'Date taken (oldest)',
  rating_desc: 'Highest rated',
  rating_asc: 'Lowest rated',
}
const SORT_KEYS = Object.keys(SORT_LABELS) as PhotoSort[]
const FILTER_KEYS: FilterKey[] = ['all', 'untagged', 'no_post']
const DEFAULT_SORT: PhotoSort = 'imported_desc'
const DEFAULT_FILTER: FilterKey = 'all'

function formatPostDate(dateString: string): string {
  return new Date(dateString).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })
}

function ImportInboxButton({
  onSelectImported,
}: {
  onSelectImported: (photoIds: string[]) => void
}) {
  const importInbox = useImportInbox()
  const [result, setResult] = useState<string | null>(null)
  const [importedIds, setImportedIds] = useState<string[]>([])

  return (
    <div className="flex items-center gap-2">
      <Button
        variant="outline"
        disabled={importInbox.isPending}
        onClick={() => {
          setResult(null)
          setImportedIds([])
          importInbox.mutate(undefined, {
            onSuccess: (data) => {
              if (!data) return
              const parts = []
              if (data.imported.length) parts.push(`${data.imported.length} new`)
              if (data.skipped_duplicates) parts.push(`${data.skipped_duplicates} already imported`)
              if (data.raw_backed_up) parts.push(`${data.raw_backed_up} RAW backed up`)
              if (data.raw_skipped_existing) {
                parts.push(`${data.raw_skipped_existing} RAW already backed up`)
              }
              if (data.raw_skipped_unconfigured) {
                parts.push(`${data.raw_skipped_unconfigured} RAW skipped (no backup folder set)`)
              }
              setResult(parts.length ? parts.join(', ') : 'Nothing new in inbox')
              setImportedIds(data.imported.map((photo) => photo.id))
            },
          })
        }}
      >
        {importInbox.isPending ? 'Importing…' : 'Import from inbox'}
      </Button>
      {result ? <span className="font-sans text-xs text-muted-foreground">{result}</span> : null}
      {importedIds.length > 0 ? (
        <Button size="sm" variant="outline" onClick={() => onSelectImported(importedIds)}>
          Select all imported
        </Button>
      ) : null}
    </div>
  )
}

function SelectionActionBar({
  selectedIds,
  onDone,
}: {
  selectedIds: string[]
  onDone: () => void
}) {
  const { data: posts } = usePosts()
  const addToAnyPost = useAddPhotosToAnyPost()
  const deletePhoto = useDeletePhoto()
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [deletingCount, setDeletingCount] = useState<number | null>(null)

  if (confirmingDelete) {
    return (
      <div className="mb-6 flex items-center gap-2 rounded-xl border border-destructive/40 bg-destructive/10 px-4 py-3">
        <span className="font-sans text-sm text-foreground">
          Delete {selectedIds.length} photo{selectedIds.length === 1 ? '' : 's'} permanently?
        </span>
        <Button
          size="sm"
          variant="destructive"
          disabled={deletingCount != null}
          onClick={async () => {
            setDeletingCount(0)
            for (const id of selectedIds) {
              await deletePhoto.mutateAsync(id)
              setDeletingCount((n) => (n ?? 0) + 1)
            }
            onDone()
          }}
        >
          {deletingCount != null
            ? `Deleting ${deletingCount}/${selectedIds.length}…`
            : 'Delete permanently'}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirmingDelete(false)}>
          Cancel
        </Button>
      </div>
    )
  }

  return (
    <div className="mb-6 flex items-center gap-3 rounded-xl border border-accent/40 bg-accent/10 px-4 py-3">
      <span className="font-sans text-sm font-medium text-foreground">
        {selectedIds.length} selected
      </span>
      <NewPostDialog
        photoIds={selectedIds}
        trigger={
          <Button size="sm" className="bg-accent text-accent-foreground hover:bg-accent/90">
            New post
          </Button>
        }
      />
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button size="sm" variant="outline" disabled={!posts?.length}>
            Add to existing post
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          {posts?.map((post) => (
            <DropdownMenuItem
              key={post.id}
              onClick={() => {
                addToAnyPost.mutate({ postId: post.id, photoIds: selectedIds }, { onSuccess: onDone })
              }}
            >
              {post.title}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      <Button size="sm" variant="outline" asChild>
        <a href={photosDownloadUrl(selectedIds)} download>
          Download
        </a>
      </Button>
      <Button size="sm" variant="destructive" onClick={() => setConfirmingDelete(true)}>
        Delete
      </Button>
      <Button size="sm" variant="ghost" onClick={onDone}>
        Cancel
      </Button>
    </div>
  )
}

function PhotosView({
  selectMode,
  setSelectMode,
}: {
  selectMode: boolean
  setSelectMode: (value: boolean) => void
}) {
  // Filter/sort/journal-entry live in the URL's query string, not local
  // state — clicking into a photo and hitting Back unmounts and remounts
  // this component, which would otherwise silently reset them to defaults.
  const [searchParams, setSearchParams] = useSearchParams()
  const rawFilter = searchParams.get('filter')
  const filter: FilterKey = FILTER_KEYS.includes(rawFilter as FilterKey)
    ? (rawFilter as FilterKey)
    : DEFAULT_FILTER
  const rawSort = searchParams.get('sort')
  const sort: PhotoSort = SORT_KEYS.includes(rawSort as PhotoSort)
    ? (rawSort as PhotoSort)
    : DEFAULT_SORT
  const journalPostId = searchParams.get('post')

  const updateParam = (key: string, value: string | null) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        if (value == null) next.delete(key)
        else next.set(key, value)
        return next
      },
      { replace: true },
    )
  }
  const setFilter = (value: FilterKey) => updateParam('filter', value === DEFAULT_FILTER ? null : value)
  const setSort = (value: PhotoSort) => updateParam('sort', value === DEFAULT_SORT ? null : value)
  const setJournalPostId = (value: string | null) => updateParam('post', value)

  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  // The last plain (non-shift) click — a shift-click range-selects from here
  // to the clicked photo, Finder/Gmail-style. Reset whenever selection mode
  // is entered/exited so a stale anchor from a previous session can't leak in.
  const [anchorIndex, setAnchorIndex] = useState<number | null>(null)
  const { data: posts } = usePosts()
  const navigate = useNavigate()

  const {
    data,
    isLoading,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfinitePhotos({
    ...(filter === 'untagged' ? { untagged: true } : filter === 'no_post' ? { no_post: true } : {}),
    ...(journalPostId ? { post_id: journalPostId } : {}),
    sort,
  })
  const photos = data?.pages.flat()
  const journalPostTitle = posts?.find((p) => p.id === journalPostId)?.title

  // Loads the next page once the sentinel below the grid scrolls into view,
  // rather than fetching the whole library up front — see useInfinitePhotos.
  const sentinelRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const node = sentinelRef.current
    if (!node || !hasNextPage) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) fetchNextPage()
      },
      { rootMargin: '600px' },
    )
    observer.observe(node)
    return () => observer.disconnect()
  }, [hasNextPage, fetchNextPage])

  const exitSelectMode = () => {
    setSelectMode(false)
    setSelectedIds(new Set())
    setAnchorIndex(null)
  }

  const selectImported = (photoIds: string[]) => {
    setSelectMode(true)
    setSelectedIds(new Set(photoIds))
    setAnchorIndex(null)
  }

  const toggleSelected = (photoId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(photoId)) next.delete(photoId)
      else next.add(photoId)
      return next
    })
  }

  /** Plain click toggles just this photo and becomes the new range anchor.
   * Shift-click adds every photo between the anchor and this one (inclusive)
   * to the selection — the anchor itself doesn't move, so a second shift-click
   * further down extends the same range rather than starting a new one from
   * the last-clicked photo (matches Finder/Gmail, not every app's variant). */
  const handlePhotoClick = (photo: PhotoRead, index: number, event: MouseEvent) => {
    if (event.shiftKey && anchorIndex != null && photos) {
      const [start, end] = anchorIndex < index ? [anchorIndex, index] : [index, anchorIndex]
      setSelectedIds((prev) => {
        const next = new Set(prev)
        for (let i = start; i <= end; i++) next.add(photos[i].id)
        return next
      })
      return
    }
    setAnchorIndex(index)
    toggleSelected(photo.id)
  }

  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 rounded-full border border-border bg-secondary/60 p-1 w-fit">
            {(
              [
                ['all', 'All'],
                ['untagged', 'Untagged'],
                ['no_post', 'No post'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={cn(
                  'rounded-full px-3 py-1 font-sans text-xs font-medium uppercase tracking-wide transition-colors',
                  filter === key
                    ? 'bg-background text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {label}
              </button>
            ))}
          </div>
          <LabeledDropdown label={journalPostTitle ? `Entry: ${journalPostTitle}` : 'Any journal entry'}>
            <DropdownMenuItem onClick={() => setJournalPostId(null)}>
              Any journal entry
            </DropdownMenuItem>
            {posts?.map((post) => (
              <DropdownMenuItem key={post.id} onClick={() => setJournalPostId(post.id)}>
                {post.title}
              </DropdownMenuItem>
            ))}
          </LabeledDropdown>
          <LabeledDropdown label={`Sort: ${SORT_LABELS[sort]}`}>
            {(Object.keys(SORT_LABELS) as PhotoSort[]).map((key) => (
              <DropdownMenuItem key={key} onClick={() => setSort(key)}>
                {SORT_LABELS[key]}
              </DropdownMenuItem>
            ))}
          </LabeledDropdown>
        </div>
        <div className="flex items-center gap-2">
          <ImportInboxButton onSelectImported={selectImported} />
          <Button variant="outline" onClick={() => (selectMode ? exitSelectMode() : setSelectMode(true))}>
            {selectMode ? 'Done selecting' : 'Select'}
          </Button>
        </div>
      </div>

      {selectMode && selectedIds.size > 0 ? (
        <SelectionActionBar selectedIds={[...selectedIds]} onDone={exitSelectMode} />
      ) : null}

      {isLoading ? (
        <p className="font-sans text-sm text-muted-foreground">Loading…</p>
      ) : !photos?.length ? (
        <div className="rounded-xl border border-dashed border-border py-24 text-center">
          <p className="font-serif text-lg text-muted-foreground">No photos yet</p>
          <p className="mt-1 font-sans text-sm text-muted-foreground">
            Import photos from the local inbox, Google Drive, or Google Photos to get started.
          </p>
          <Button asChild variant="outline" className="mt-4">
            <a href="/settings">Go to Settings</a>
          </Button>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-x-5 gap-y-8 sm:grid-cols-3 lg:grid-cols-4">
          {photos.map((photo, i) => (
            <PhotoCard
              key={photo.id}
              photo={photo}
              selected={selectMode ? selectedIds.has(photo.id) : undefined}
              onClick={(event) =>
                selectMode
                  ? handlePhotoClick(photo, i, event)
                  : navigate(`/photos/${photo.id}`, {
                      state: { photoIds: photos.map((p) => p.id) },
                    })
              }
            />
          ))}
        </div>
      )}

      {photos?.length ? (
        <div ref={sentinelRef} className="flex justify-center py-8">
          {isFetchingNextPage ? (
            <p className="font-sans text-sm text-muted-foreground">Loading more…</p>
          ) : null}
        </div>
      ) : null}
    </>
  )
}

function JournalView() {
  const { data: posts, isLoading } = usePosts()
  const sorted = [...(posts ?? [])].sort((a, b) => b.post_date.localeCompare(a.post_date))

  if (isLoading) {
    return <p className="font-sans text-sm text-muted-foreground">Loading…</p>
  }

  if (!sorted.length) {
    return (
      <div className="rounded-xl border border-dashed border-border py-24 text-center">
        <p className="font-serif text-lg text-muted-foreground">No journal entries yet</p>
        <p className="mt-1 font-sans text-sm text-muted-foreground">
          Create a post to start writing about your photos.
        </p>
      </div>
    )
  }

  return (
    <div className="flex flex-col divide-y divide-border rounded-xl border border-border">
      {sorted.map((post) => (
        <Link
          key={post.id}
          to={`/posts/${post.id}`}
          className="flex items-center justify-between gap-4 px-5 py-4 transition-colors hover:bg-secondary/40"
        >
          <div>
            <p className="font-serif text-lg text-foreground">{post.title}</p>
            <p className="mt-0.5 font-sans text-xs text-muted-foreground">
              {formatPostDate(post.post_date)}
            </p>
          </div>
          <span
            className={cn(
              'eyebrow shrink-0 rounded-full px-2.5 py-1',
              post.status === 'published'
                ? 'bg-accent/15 text-accent'
                : 'bg-secondary text-muted-foreground',
            )}
          >
            {post.status}
          </span>
        </Link>
      ))}
    </div>
  )
}

export function Library() {
  const [view, setView] = useState<ViewKey>('photos')
  const [selectMode, setSelectMode] = useState(false)

  // While selecting photos, the only "New post" entry point that makes sense is
  // the selection action bar's (which attaches the selection) — showing this
  // one at the same time invited exactly the mistake it caused: clicking it
  // instead and getting an empty post, with no visible difference between the
  // two "New post" buttons to warn you which one you'd used.
  const showHeaderNewPost = !(view === 'photos' && selectMode)

  return (
    <div className="mx-auto max-w-6xl px-6 py-10">
      <div className="mb-8 flex items-center justify-between gap-4">
        <h1 className="font-serif text-3xl text-foreground">Library</h1>
        <div className="flex items-center gap-3">
          <div className="flex gap-1 rounded-full border border-border bg-secondary/60 p-1">
            {(
              [
                ['photos', 'Photos'],
                ['journal', 'Journal'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setView(key)}
                className={cn(
                  'rounded-full px-3 py-1 font-sans text-xs font-medium uppercase tracking-wide transition-colors',
                  view === key
                    ? 'bg-background text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {label}
              </button>
            ))}
          </div>
          {showHeaderNewPost ? <NewPostDialog /> : null}
        </div>
      </div>

      {view === 'photos' ? (
        <PhotosView selectMode={selectMode} setSelectMode={setSelectMode} />
      ) : (
        <JournalView />
      )}
    </div>
  )
}
