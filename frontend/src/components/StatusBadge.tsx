import { Loader2 } from 'lucide-react'

type Tone = 'ok' | 'busy' | 'bad' | 'neutral' | 'warn'

const TONES: Record<Tone, string> = {
  ok: 'bg-accent-soft text-accent',
  busy: 'bg-sidebar text-muted',
  bad: 'bg-danger-soft text-danger',
  warn: 'bg-warn-soft text-warn',
  neutral: 'bg-canvas text-muted border border-line',
}

const MEETING: Record<string, { label: string; tone: Tone }> = {
  ready: { label: 'Ready', tone: 'ok' },
  indexing: { label: 'Indexing', tone: 'busy' },
  failed: { label: 'Failed', tone: 'bad' },
  deleting: { label: 'Deleting', tone: 'busy' },
}

export function Badge({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}
    >
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const meta = MEETING[status] ?? { label: status, tone: 'neutral' as Tone }
  const busy = status === 'indexing' || status === 'deleting'
  return (
    <Badge tone={meta.tone}>
      {busy ? (
        <Loader2 className="size-3 animate-spin" aria-hidden />
      ) : (
        <span className="size-1.5 rounded-full bg-current" aria-hidden />
      )}
      {meta.label}
    </Badge>
  )
}

const SOURCE: Record<string, string> = {
  uploaded: 'Upload',
  demo: 'Demo',
  recorded: 'Recording',
  audio_upload: 'Audio',
}

export function SourceBadge({ source }: { source: string }) {
  return <Badge tone="neutral">{SOURCE[source] ?? source}</Badge>
}
