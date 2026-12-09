import { AlertTriangle, AudioLines, Info, Loader2, RotateCw, ShieldOff } from 'lucide-react'
import { Fragment } from 'react'
import { Link } from 'react-router-dom'
import type { Message } from '../../api/client'
import { errorText } from '../../lib/errors'
import { formatMs } from '../../lib/format'
import { splitAnswer } from './answerSegments'
import { DiagnosticsPanel } from './DiagnosticsPanel'

export type PendingQuestion = { clientId: string; content: string; error: unknown | null }

function Bold({ text }: { text: string }) {
  // Models often emit **bold**; render it without interpreting any other markup.
  return (
    <>
      {text.split(/(\*\*[^*\n]+\*\*)/g).map((part, i) =>
        part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
          <strong key={i}>{part.slice(2, -2)}</strong>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  )
}

function AnswerText({
  message,
  activeNumber,
  onCite,
}: {
  message: Message
  activeNumber: number | null
  onCite: (n: number) => void
}) {
  const known = new Set(message.citations.map((c) => c.number))
  return (
    <div className="whitespace-pre-line leading-relaxed">
      {splitAnswer(message.content).map((segment, i) =>
        segment.kind === 'text' ? (
          <Bold key={i} text={segment.value} />
        ) : known.has(segment.number) ? (
          <button
            key={i}
            type="button"
            onClick={(event) => {
              // The message container's click clears the selection; keep this one.
              event.stopPropagation()
              onCite(segment.number)
            }}
            aria-label={`Show source ${segment.number}`}
            className={`mx-0.5 inline-grid h-5 min-w-5 place-items-center rounded border px-1 align-text-bottom text-[11px] font-semibold ${
              activeNumber === segment.number
                ? 'border-accent bg-accent text-white'
                : 'border-accent/30 bg-accent-soft text-accent hover:bg-accent hover:text-white'
            }`}
          >
            {segment.number}
          </button>
        ) : null,
      )}
    </div>
  )
}

function AssistantMessage({
  message,
  selected,
  activeNumber,
  onSelect,
  showDiagnostics,
}: {
  message: Message
  selected: boolean
  activeNumber: number | null
  onSelect: (n: number | null) => void
  showDiagnostics: boolean
}) {
  if (message.status === 'redacted') {
    return (
      <div className="flex gap-3 rounded-lg border border-line bg-canvas px-4 py-3 text-muted">
        <ShieldOff className="mt-0.5 size-4 shrink-0" aria-hidden />
        <p>{message.content}</p>
      </div>
    )
  }
  const insufficient = message.answer_status === 'insufficient_evidence'
  return (
    <div
      className={`rounded-xl border px-4 py-3 ${selected ? 'border-accent/40' : 'border-transparent'}`}
      onClick={() => onSelect(null)}
    >
      <div className="mb-2 flex items-center gap-2.5">
        <span className="grid size-7 place-items-center rounded-md bg-accent text-white">
          <AudioLines className="size-4" aria-hidden />
        </span>
        <div>
          <p className="font-semibold leading-tight">MeetIQ</p>
          <p className="text-xs text-muted">
            {insufficient ? 'No supporting evidence found' : 'Based on your meeting transcripts'}
          </p>
        </div>
      </div>
      {message.answer_status === 'partial' && (
        <p className="mb-2 flex items-center gap-2 rounded-md bg-warn-soft px-3 py-1.5 text-[13px] text-warn">
          <AlertTriangle className="size-3.5" aria-hidden />
          Partial answer: the meetings only cover part of this question.
        </p>
      )}
      {insufficient ? (
        <p className="flex gap-2 rounded-md bg-canvas px-3 py-2 text-muted">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>{message.content}</span>
        </p>
      ) : (
        <AnswerText
          message={message}
          activeNumber={selected ? activeNumber : null}
          onCite={(n) => onSelect(n)}
        />
      )}
      {message.citations.length > 0 && (
        <p className="mt-3 text-xs text-muted">
          {message.citations.length} supporting source{message.citations.length === 1 ? '' : 's'}
        </p>
      )}
      {message.citations.length > 0 && (
        // Narrow screens hide the sources panel, so list the sources inline.
        <ol className="mt-2 flex flex-col gap-1 text-xs lg:hidden">
          {message.citations.map((c) => (
            <li key={c.number}>
              <Link className="text-accent" to={`/meetings/${c.meeting_id}?turn=${c.turn_id}`}>
                [{c.number}] {c.meeting_title} · {c.speaker} · {formatMs(c.start_ms)}
              </Link>
            </li>
          ))}
        </ol>
      )}
      {showDiagnostics && message.diagnostics && <DiagnosticsPanel diagnostics={message.diagnostics} />}
    </div>
  )
}

export function MessageList({
  messages,
  pending,
  selectedId,
  activeNumber,
  onSelect,
  onRetry,
  showDiagnostics,
}: {
  showDiagnostics: boolean
  messages: Message[]
  pending: PendingQuestion | null
  selectedId: string | null
  activeNumber: number | null
  onSelect: (messageId: string, citation: number | null) => void
  onRetry: () => void
}) {
  return (
    <ol className="flex flex-col gap-5">
      {messages.map((message) => (
        <li key={message.id}>
          {message.role === 'user' ? (
            <div className="ml-auto w-fit max-w-[80%] whitespace-pre-line rounded-xl bg-sidebar px-4 py-2.5">
              {message.content}
            </div>
          ) : (
            <AssistantMessage
              message={message}
              selected={message.id === selectedId}
              activeNumber={activeNumber}
              onSelect={(n) => onSelect(message.id, n)}
              showDiagnostics={showDiagnostics}
            />
          )}
        </li>
      ))}
      {pending && (
        <li className="flex flex-col gap-3">
          <div className="ml-auto w-fit max-w-[80%] whitespace-pre-line rounded-xl bg-sidebar px-4 py-2.5">
            {pending.content}
          </div>
          {pending.error ? (
            <div role="alert" className="flex items-center gap-3 rounded-lg bg-danger-soft px-4 py-3 text-danger">
              <AlertTriangle className="size-4 shrink-0" aria-hidden />
              <span className="flex-1">{errorText(pending.error)}</span>
              <button type="button" className="btn-secondary" onClick={onRetry}>
                <RotateCw className="size-3.5" aria-hidden />
                Retry
              </button>
            </div>
          ) : (
            <p role="status" className="flex items-center gap-2 px-4 text-muted">
              <Loader2 className="size-4 animate-spin" aria-hidden />
              Searching your meetings…
            </p>
          )}
        </li>
      )}
    </ol>
  )
}
