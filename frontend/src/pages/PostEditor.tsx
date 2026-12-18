import { useRef, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { useUploadPhoto } from '@/api/hooks/usePhotos'
import { useAddPhotosToPost, usePost, useUpdatePost } from '@/api/hooks/usePosts'
import { useSectionTemplates } from '@/api/hooks/useSectionTemplates'
import { DropdownMenuItem } from '@/components/ui/dropdown-menu'
import { LabeledDropdown } from '@/components/LabeledDropdown'
import { PhotoCard } from '@/components/PhotoCard'
import { PostCritiqueSection } from '@/components/PostCritiqueSection'
import { SectionEditor } from '@/components/SectionEditor'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { components } from '@/api/schema'

type PhotoRead = components['schemas']['PhotoRead']

type PostPhotoSort = 'post_order' | 'rating_desc' | 'rating_asc'
const SORT_LABELS: Record<PostPhotoSort, string> = {
  post_order: 'Post order',
  rating_desc: 'Highest rated',
  rating_asc: 'Lowest rated',
}
const SORT_KEYS = Object.keys(SORT_LABELS) as PostPhotoSort[]
const DEFAULT_SORT: PostPhotoSort = 'post_order'

function sortPhotos(photos: PhotoRead[], sort: PostPhotoSort): PhotoRead[] {
  if (sort === 'post_order') return photos
  // Unrated photos sink to the bottom regardless of direction — matches the
  // Library grid's rating sort convention (core/services/photos.py).
  return [...photos].sort((a, b) => {
    if (a.rating == null) return b.rating == null ? 0 : 1
    if (b.rating == null) return -1
    return sort === 'rating_desc' ? b.rating - a.rating : a.rating - b.rating
  })
}

export function PostEditor() {
  const { postId } = useParams<{ postId: string }>()
  const navigate = useNavigate()
  const { data: post, isLoading } = usePost(postId)
  const { data: templates } = useSectionTemplates()
  const addPhotos = useAddPhotosToPost(postId ?? '')
  const updatePost = useUpdatePost(postId ?? '')
  const uploadPhoto = useUploadPhoto()
  const [newPhotoRef, setNewPhotoRef] = useState('')
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Lives in the URL, not local state — clicking into a photo and hitting
  // Back unmounts/remounts this page, which would otherwise silently reset
  // the sort back to post order (see the same fix in Library.tsx).
  const [searchParams, setSearchParams] = useSearchParams()
  const rawSort = searchParams.get('sort')
  const sort: PostPhotoSort = SORT_KEYS.includes(rawSort as PostPhotoSort)
    ? (rawSort as PostPhotoSort)
    : DEFAULT_SORT
  const setSort = (value: PostPhotoSort) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        if (value === DEFAULT_SORT) next.delete('sort')
        else next.set('sort', value)
        return next
      },
      { replace: true },
    )
  }

  const handleFileSelected = (file: File | undefined) => {
    if (!file) return
    setUploadError(null)
    uploadPhoto.mutate(file, {
      onSuccess: (photo) => {
        if (photo) addPhotos.mutate([photo.short_code])
      },
      onError: () => setUploadError('Upload failed — please try again.'),
    })
  }

  if (isLoading) {
    return <p className="mx-auto max-w-6xl px-6 py-10 font-sans text-sm text-muted-foreground">Loading…</p>
  }
  if (!post) {
    return <p className="mx-auto max-w-6xl px-6 py-10 font-sans text-sm text-muted-foreground">Post not found.</p>
  }

  const sortedPhotos = sortPhotos(post.photos, sort)

  const openPhoto = (photoId: string) => {
    navigate(`/photos/${photoId}`, { state: { photoIds: sortedPhotos.map((p) => p.id) } })
  }

  const postDate = new Date(post.post_date).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })

  const sectionsByKey = new Map(
    post.sections.map((section) => [section.section_template_id, section]),
  )

  return (
    <div className="mx-auto max-w-6xl px-6 py-12">
      <div className="mb-10">
        <div className="mb-2 flex items-start justify-between gap-3">
          <p className="eyebrow">{postDate} · {post.status}</p>
          <Button
            size="sm"
            disabled={updatePost.isPending}
            className="bg-accent text-accent-foreground hover:bg-accent/90"
            onClick={() =>
              updatePost.mutate({ status: post.status === 'published' ? 'draft' : 'published' })
            }
          >
            {updatePost.isPending
              ? 'Saving…'
              : post.status === 'published'
                ? 'Unpublish'
                : 'Publish'}
          </Button>
        </div>
        <h1 className="font-serif text-4xl leading-tight text-foreground">{post.title}</h1>
        {post.tags.length > 0 ? (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {post.tags.map((tag) => (
              <span key={tag.id} className="eyebrow">
                #{tag.name}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      {post.photos.length > 0 ? (
        <>
          <div className="mb-3 flex justify-end">
            <LabeledDropdown label={`Sort: ${SORT_LABELS[sort]}`}>
              {SORT_KEYS.map((key) => (
                <DropdownMenuItem key={key} onClick={() => setSort(key)}>
                  {SORT_LABELS[key]}
                </DropdownMenuItem>
              ))}
            </LabeledDropdown>
          </div>
          <div className="mb-12 grid grid-cols-2 gap-3 sm:grid-cols-3">
            {sortedPhotos.map((photo) => (
              <PhotoCard
                key={photo.id}
                photo={photo}
                onClick={() => openPhoto(photo.id)}
                derivative="medium"
              />
            ))}
          </div>
        </>
      ) : null}

      <div className="mb-12 flex flex-col gap-2">
        <div className="flex gap-2">
          <Input
            placeholder="Add photo by short code…"
            value={newPhotoRef}
            onChange={(event) => setNewPhotoRef(event.target.value)}
          />
          <Button
            variant="outline"
            disabled={!newPhotoRef || addPhotos.isPending}
            onClick={() => {
              addPhotos.mutate([newPhotoRef], { onSuccess: () => setNewPhotoRef('') })
            }}
          >
            Add
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(event) => {
              handleFileSelected(event.target.files?.[0])
              event.target.value = ''
            }}
          />
          <Button
            variant="outline"
            disabled={uploadPhoto.isPending}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploadPhoto.isPending ? 'Uploading…' : 'Upload photo'}
          </Button>
        </div>
        {uploadError ? <p className="font-sans text-xs text-destructive">{uploadError}</p> : null}
      </div>

      {templates?.map((template) =>
        template.key === 'ai_notes' ? (
          <PostCritiqueSection
            key={template.id}
            postId={post.id}
            sectionKey={template.key}
            label={template.label}
            initialContent={sectionsByKey.get(template.id)?.content_markdown ?? ''}
            photos={post.photos}
            clickToEdit={post.status !== 'published'}
            onPhotoClick={(photo) => openPhoto(photo.id)}
          />
        ) : (
          <SectionEditor
            key={template.id}
            postId={post.id}
            sectionKey={template.key}
            label={template.label}
            initialContent={sectionsByKey.get(template.id)?.content_markdown ?? ''}
            photos={post.photos}
            clickToEdit={post.status !== 'published'}
            onPhotoClick={(photo) => openPhoto(photo.id)}
          />
        ),
      )}
    </div>
  )
}
