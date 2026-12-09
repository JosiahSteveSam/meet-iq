import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Check, Loader2, Trash2, Users } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type DraftTurn, type TranscriptDraft } from '../../api/client'
import { keys } from '../../api/queries'
import { ErrorState } from '../../components/States'
import { Badge } from '../../components/StatusBadge'
import { formatMs } from '../../lib/format'

export function ReviewDraft({
  draft,
  initialTitle,
  sourceType,
  onDiscard,
}: {
  draft: TranscriptDraft
  initialTitle: string
  sourceType: 'recorded' | 'audio_upload'
  onDiscard: () => void
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [title, setTitle] = useState(initialTitle)
  const [date, setDate] = useState('')
  const [turns, setTurns] = useState<DraftTurn[]>(draft.turns)
  const kept = turns.filter((t) => t.text.trim() && t.speaker.trim())
  const save = useMutation({
    mutationFn: () =>
      api.saveDraft({
        title: title.trim(),
        meeting_date: date || null,
        source_type: sourceType,
        duration_ms: draft.duration_ms ?? null,
        turns: kept,
      }),
    onSuccess: (meeting) => {
      void queryClient.invalidateQueries({ queryKey: keys.allMeetings })
      navigate(`/meetings/${meeting.id}`)
    },
  })
  const update = (index: number, patch: Partial<DraftTurn>) =>
    setTurns((current) => current.map((t, i) => (i === index ? { ...t, ...patch } : t)))

  return (
    <div className="mx-auto max-w-[1180px] px-9 py-9">
      <div className="flex items-start justify-between gap-6">
        <div>
          <p className="eyebrow">Capture / Review</p>
          <h1 className="mt-2 text-[30px] font-bold tracking-tight">Review transcript</h1>
          <p className="mt-1.5 text-muted">Correct the draft before adding it to your meeting library.</p>
        </div>
        <div className="flex gap-2">
          <button type="button" className="btn-secondary" onClick={onDiscard} disabled={save.isPending}>
            <Trash2 className="size-4" aria-hidden />
            Discard draft
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={!title.trim() || kept.length === 0 || save.isPending}
            onClick={() => save.mutate()}
          >
            {save.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Check className="size-4" aria-hidden />}
            {save.isPending ? 'Saving…' : 'Save meeting'}
          </button>
        </div>
      </div>
      {save.isError && (
        <div className="mt-4">
          <ErrorState error={save.error} title="The meeting could not be saved" />
        </div>
      )}

      <div className="mt-7 grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <section className="card" aria-labelledby="draft-heading">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <div>
              <h2 id="draft-heading" className="text-[16px] font-semibold">
                Transcript draft
              </h2>
              <p className="text-xs text-muted">Timestamped segments · editable before save</p>
            </div>
            <Badge tone="warn">Needs review</Badge>
          </div>
          <ol className="divide-y divide-line px-5">
            {turns.map((turn, index) => (
              <li key={index} className="grid grid-cols-[72px_140px_minmax(0,1fr)] items-start gap-3 py-3">
                <span className="pt-2 font-mono text-xs text-muted">{formatMs(turn.start_ms)}</span>
                <label>
                  <span className="sr-only">Speaker for segment {index + 1}</span>
                  <input
                    className="input"
                    value={turn.speaker}
                    maxLength={120}
                    onChange={(e) => update(index, { speaker: e.target.value })}
                  />
                </label>
                <label>
                  <span className="sr-only">Text for segment {index + 1}</span>
                  <textarea
                    className="input min-h-16 resize-y"
                    value={turn.text}
                    onChange={(e) => update(index, { text: e.target.value })}
                  />
                </label>
              </li>
            ))}
          </ol>
          <p className="border-t border-line px-5 py-3 text-xs text-muted">
            Timestamps are relative to the start of the recording. Segments left empty are not saved.
          </p>
        </section>

        <aside className="flex flex-col gap-4">
          <section className="card p-5">
            <h2 className="font-semibold">Meeting details</h2>
            <label className="mt-3 block text-[13px] font-medium">
              Meeting title
              <input className="input mt-1" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
            </label>
            <label className="mt-3 block text-[13px] font-medium">
              Date (optional)
              <input type="date" className="input mt-1" value={date} onChange={(e) => setDate(e.target.value)} />
            </label>
            <p className="mt-3 flex items-center justify-between text-[13px] text-muted">
              Source <Badge tone="neutral">{sourceType === 'recorded' ? 'Recorded' : 'Audio upload'}</Badge>
            </p>
          </section>
          <section className="rounded-xl border border-line bg-accent-soft/60 p-5">
            <h2 className="flex items-center gap-2 font-semibold">
              <Users className="size-4" aria-hidden />
              Check speaker labels
            </h2>
            <p className="mt-1 text-[13px] text-muted">
              Transcription does not identify speakers. Replace Unknown with a name only if you can verify it.
            </p>
          </section>
        </aside>
      </div>
    </div>
  )
}
