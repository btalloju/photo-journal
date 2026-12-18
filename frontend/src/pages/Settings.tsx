import { useState } from 'react'

import {
  useCreateSectionTemplate,
  useSectionTemplates,
  useUpdateSectionTemplate,
} from '@/api/hooks/useSectionTemplates'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

function SectionTemplateRow({
  id,
  templateKey,
  label,
}: {
  id: string
  templateKey: string
  label: string
}) {
  const [value, setValue] = useState(label)
  const [editing, setEditing] = useState(false)
  const update = useUpdateSectionTemplate()

  return (
    <div className="flex items-center justify-between gap-4 border-b border-border py-3 last:border-0">
      <div>
        {editing ? (
          <Input
            autoFocus
            value={value}
            onChange={(event) => setValue(event.target.value)}
            onBlur={() => {
              setEditing(false)
              if (value !== label) update.mutate({ templateId: id, label: value })
            }}
            className="h-8 w-56"
          />
        ) : (
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="font-serif text-lg text-foreground hover:text-accent"
          >
            {label}
          </button>
        )}
        <p className="font-sans text-xs uppercase tracking-wide text-muted-foreground">
          {templateKey}
        </p>
      </div>
    </div>
  )
}

export function Settings() {
  const { data: templates } = useSectionTemplates()
  const createTemplate = useCreateSectionTemplate()
  const [newKey, setNewKey] = useState('')
  const [newLabel, setNewLabel] = useState('')

  return (
    <div className="mx-auto max-w-2xl px-6 py-12">
      <h1 className="mb-10 font-serif text-3xl text-foreground">Settings</h1>

      <section className="mb-12">
        <h2 className="eyebrow mb-4">Section templates</h2>
        <div className="rounded-xl border border-border px-4">
          {templates?.map((template) => (
            <SectionTemplateRow
              key={template.id}
              id={template.id}
              templateKey={template.key}
              label={template.label}
            />
          ))}
        </div>
        <div className="mt-4 flex gap-2">
          <Input
            placeholder="key (e.g. gear_used)"
            value={newKey}
            onChange={(event) => setNewKey(event.target.value)}
            className="w-40"
          />
          <Input
            placeholder="Label"
            value={newLabel}
            onChange={(event) => setNewLabel(event.target.value)}
          />
          <Button
            variant="outline"
            disabled={!newKey || !newLabel || createTemplate.isPending}
            onClick={() => {
              createTemplate.mutate(
                { key: newKey, label: newLabel, position: templates?.length ?? 0, is_default: false },
                { onSuccess: () => { setNewKey(''); setNewLabel('') } },
              )
            }}
          >
            Add
          </Button>
        </div>
      </section>

      <section className="mb-12">
        <h2 className="eyebrow mb-4">Google connections</h2>
        <p className="font-sans text-sm text-muted-foreground">
          Google Drive and Google Photos import require <code>GOOGLE_OAUTH_CLIENT_ID</code> and{' '}
          <code>GOOGLE_OAUTH_CLIENT_SECRET</code> to be configured in the server's <code>.env</code>.
          Once set, use <code>POST /api/v1/photos/import/drive</code> or the Google Photos picker
          flow to import — see <code>docs/MCP_SETUP.md</code> and §3.2/§3.3 of the product spec.
        </p>
      </section>

      <section>
        <h2 className="eyebrow mb-4">MCP access token</h2>
        <p className="font-sans text-sm text-muted-foreground">
          The token Claude/ChatGPT use to connect to this app's MCP server is set via{' '}
          <code>MCP_API_TOKEN</code> in the server's <code>.env</code> file. There's no in-app
          rotation yet — the app can't safely rewrite its own <code>.env</code> at runtime — so to
          rotate it, edit <code>.env</code> and restart the <code>mcp</code> service. See{' '}
          <code>docs/MCP_SETUP.md</code>.
        </p>
      </section>
    </div>
  )
}
