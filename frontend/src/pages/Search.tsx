import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useSearch } from '@/api/hooks/useSearch'
import { PhotoCard } from '@/components/PhotoCard'
import { Input } from '@/components/ui/input'

export function Search() {
  const [query, setQuery] = useState('')
  const { data: results, isFetching } = useSearch({ q: query || undefined })
  const hasNoResults =
    !isFetching && query && results?.posts.length === 0 && results?.photos.length === 0

  return (
    <div className="mx-auto max-w-2xl px-6 py-12">
      <h1 className="mb-6 font-serif text-3xl text-foreground">Search</h1>
      <Input
        autoFocus
        placeholder="Search posts and photos by title, notes, camera, or tags…"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        className="mb-10 h-12 rounded-full px-5 font-serif text-lg"
      />

      {isFetching ? <p className="font-sans text-sm text-muted-foreground">Searching…</p> : null}

      {hasNoResults ? (
        <p className="font-sans text-sm text-muted-foreground">
          No posts or photos found for “{query}”.
        </p>
      ) : null}

      {results?.photos.length ? (
        <div className="mb-10">
          <h2 className="eyebrow mb-3">Photos</h2>
          <div className="grid grid-cols-3 gap-3">
            {results.photos.map((photo) => {
              const post = photo.posts[0]
              const card = <PhotoCard photo={photo} />
              return post ? (
                <Link key={photo.id} to={`/posts/${post.id}`}>
                  {card}
                </Link>
              ) : (
                <div key={photo.id}>{card}</div>
              )
            })}
          </div>
        </div>
      ) : null}

      {results?.posts.length ? (
        <div>
          {results.photos.length ? <h2 className="eyebrow mb-3">Posts</h2> : null}
          <div className="flex flex-col divide-y divide-border">
            {results.posts.map((post) => (
              <Link
                key={post.id}
                to={`/posts/${post.id}`}
                className="group flex gap-4 py-5 first:pt-0"
              >
                <div className="min-w-0 flex-1">
                  <p className="eyebrow mb-1">
                    {new Date(post.post_date).toLocaleDateString(undefined, {
                      year: 'numeric',
                      month: 'short',
                      day: 'numeric',
                    })}
                  </p>
                  <h2 className="font-serif text-xl text-foreground group-hover:text-accent">
                    {post.title}
                  </h2>
                  <p
                    className="prose-section mt-1 line-clamp-2 text-base text-muted-foreground [&_b]:text-foreground [&_b]:not-italic"
                    dangerouslySetInnerHTML={{ __html: post.snippet }}
                  />
                  {post.tags.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {post.tags.map((tag) => (
                        <span key={tag} className="eyebrow">
                          #{tag}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
              </Link>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  )
}
