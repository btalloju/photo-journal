import type { ReactNode } from 'react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useCreatePost } from '@/api/hooks/usePosts'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'

function today(): string {
  return new Date().toISOString().slice(0, 10)
}

export function NewPostDialog({
  photoIds = [],
  trigger,
}: {
  /** Photo ids to attach at creation time — e.g. a multi-selection from the
   * Library grid. Defaults to none for the plain "New post" header button. */
  photoIds?: string[]
  trigger?: ReactNode
} = {}) {
  const [open, setOpen] = useState(false)
  const [title, setTitle] = useState('')
  const [postDate, setPostDate] = useState(today)
  const navigate = useNavigate()
  const createPost = useCreatePost()

  const handleCreate = () => {
    createPost.mutate(
      { title, post_date: postDate, photo_ids: photoIds, sections: {}, tags: [] },
      {
        onSuccess: (post) => {
          setOpen(false)
          setTitle('')
          setPostDate(today())
          navigate(`/posts/${post.id}`)
        },
      },
    )
  }

  const handleOpenChange = (nextOpen: boolean) => {
    setOpen(nextOpen)
    // Reset on every open, not just on successful creation — otherwise closing
    // the dialog without submitting (Escape, backdrop click, the X button)
    // leaves stale title/date state for the next time it's opened, since this
    // component instance stays mounted across opens/closes.
    if (nextOpen) {
      setTitle('')
      setPostDate(today())
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger asChild>{trigger ?? <Button>New post</Button>}</DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="font-serif text-xl">New post</DialogTitle>
        </DialogHeader>
        <div className="flex flex-col gap-3">
          <Input
            autoFocus
            placeholder="Title"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            onKeyDown={(event) => event.key === 'Enter' && title && handleCreate()}
            className="font-serif text-lg"
          />
          <Input
            type="date"
            value={postDate}
            onChange={(event) => setPostDate(event.target.value)}
          />
        </div>
        <Button disabled={!title || createPost.isPending} onClick={handleCreate}>
          {createPost.isPending ? 'Creating…' : 'Create'}
        </Button>
      </DialogContent>
    </Dialog>
  )
}
