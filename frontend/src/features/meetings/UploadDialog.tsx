import { useMutation, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, FileText, Loader2, Upload, XCircle } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type UploadOutcome } from '../../api/client'
import { keys, useConfig } from '../../api/queries'
import { Dialog } from '../../components/Dialog'
import { ErrorState } from '../../components/States'
import { Badge } from '../../components/StatusBadge'

type Draft = { file: File; title: string; date: string }

function stem(name: string): string {
  return name.replace(/\.[^.]+$/, '')
}

function kib(bytes: number): string {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KB`
}

function OutcomeRow({ outcome }: { outcome: UploadOutcome }) {
  const line = outcome.error?.details?.line
  return (
    <li className="flex items-start gap-3 rounded-lg border border-line px-3 py-2.5">
      {outcome.outcome === 'ready' ? (
        <CircleCheck className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden />
      ) : (
        <XCircle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
      )}
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{outcome.filename}</p>
        {outcome.error && (
          <p className="text-[13px] text-danger">
            {outcome.error.message}
            {typeof line === 'number' &&
              !outcome.error.message.includes(`line ${line}`) &&
              ` (line ${line})`}
          </p>
        )}
      </div>
      {outcome.outcome === 'ready' && outcome.meeting_id ? (
        <Link className="text-[13px] font-medium text-accent" to={`/meetings/${outcome.meeting_id}`}>
          Open
        </Link>
      ) : (
        <Badge tone={outcome.outcome === 'failed' ? 'warn' : 'bad'}>
          {outcome.outcome === 'failed' ? 'Saved, not indexed' : 'Rejected'}
        </Badge>
      )}
    </li>
  )
}

export function UploadDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient()
  const config = useConfig()
  const maxFiles = config.data?.limits.max_files ?? 5
  const maxBytes = config.data?.limits.transcript_max_bytes
  const [drafts, setDrafts] = useState<Draft[]>([])
  const upload = useMutation({
    mutationFn: () =>
      api.uploadMeetings(
        drafts.map((d) => d.file),
        drafts.map((d) => ({ title: d.title.trim() || null, meeting_date: d.date || null })),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.allMeetings }),
  })

  const choose = (list: FileList | null) => {
    upload.reset()
    const files = Array.from(list ?? []).slice(0, maxFiles)
    setDrafts(files.map((file) => ({ file, title: stem(file.name), date: '' })))
  }
  const update = (index: number, patch: Partial<Draft>) =>
    setDrafts((current) => current.map((d, i) => (i === index ? { ...d, ...patch } : d)))

  const results = upload.data?.items
  return (
    <Dialog
      wide
      title="Import transcripts"
      description="Add existing meeting transcripts to your library."
      onClose={onClose}
      footer={
        results ? (
          <button type="button" className="btn-primary" onClick={onClose}>
            Done
          </button>
        ) : (
          <>
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={drafts.length === 0 || upload.isPending}
              onClick={() => upload.mutate()}
            >
              {upload.isPending ? (
                <Loader2 className="size-4 animate-spin" aria-hidden />
              ) : (
                <Upload className="size-4" aria-hidden />
              )}
              {upload.isPending
                ? 'Importing…'
                : `Import ${drafts.length || ''} transcript${drafts.length === 1 ? '' : 's'}`}
            </button>
          </>
        )
      }
    >
      {results ? (
        <div>
          <p className="mb-3 font-semibold">Import results</p>
          <ul className="flex flex-col gap-2">
            {results.map((outcome, i) => (
              <OutcomeRow key={`${outcome.filename}-${i}`} outcome={outcome} />
            ))}
          </ul>
        </div>
      ) : (
        <div className="flex flex-col gap-5">
          <label className="flex cursor-pointer flex-col items-center rounded-xl border border-dashed border-line bg-canvas px-6 py-8 text-center hover:border-accent">
            <span className="mb-3 grid size-10 place-items-center rounded-lg border border-line bg-surface text-muted">
              <Upload className="size-4" aria-hidden />
            </span>
            <span className="font-semibold">Choose text files</span>
            <span className="mt-1 text-xs text-muted">
              UTF-8 .txt · up to {maxFiles} files
              {maxBytes ? ` · ${(maxBytes / 1024 / 1024).toFixed(0)} MiB each` : ''}
            </span>
            <input
              type="file"
              accept=".txt,text/plain"
              multiple
              className="sr-only"
              onChange={(event) => choose(event.target.files)}
            />
          </label>

          {drafts.length > 0 && (
            <div className="flex flex-col gap-3">
              {drafts.map((draft, index) => (
                <div key={`${draft.file.name}-${index}`} className="rounded-lg border border-line p-3">
                  <div className="mb-3 flex items-center gap-3">
                    <FileText className="size-4 text-muted" aria-hidden />
                    <span className="flex-1 truncate font-medium">{draft.file.name}</span>
                    <span className="text-xs text-muted">{kib(draft.file.size)}</span>
                  </div>
                  <div className="grid grid-cols-[1fr_180px] gap-3">
                    <label className="text-[13px] font-medium">
                      Meeting title
                      <input
                        className="input mt-1"
                        value={draft.title}
                        maxLength={200}
                        onChange={(e) => update(index, { title: e.target.value })}
                      />
                    </label>
                    <label className="text-[13px] font-medium">
                      Meeting date (optional)
                      <input
                        type="date"
                        className="input mt-1"
                        value={draft.date}
                        onChange={(e) => update(index, { date: e.target.value })}
                      />
                    </label>
                  </div>
                </div>
              ))}
            </div>
          )}

          {upload.isError && <ErrorState error={upload.error} title="Import failed" />}

          <div className="rounded-lg border border-line bg-accent-soft/50 px-4 py-3">
            <p className="text-[13px] font-semibold">Expected transcript format</p>
            <code className="mt-1 block font-mono text-xs text-muted">
              [00:00:12] Sarah: Let's prioritize authentication.
            </code>
          </div>
        </div>
      )}
    </Dialog>
  )
}
