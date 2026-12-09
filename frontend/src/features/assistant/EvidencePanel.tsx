import { ArrowRight, FileSearch } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import type { Citation } from '../../api/client'
import { formatDate, formatMs } from '../../lib/format'

export function EvidencePanel({
  citations,
  activeNumber,
}: {
  citations: Citation[]
  activeNumber: number | null
}) {
  const refs = useRef(new Map<number, HTMLLIElement>())
  useEffect(() => {
    if (activeNumber !== null) refs.current.get(activeNumber)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [activeNumber])

  return (
    <aside className="hidden w-[320px] shrink-0 flex-col border-l lg:flex border-line bg-canvas" aria-labelledby="sources-heading">
      <div className="px-5 pb-3 pt-6">
        <h2 id="sources-heading" className="text-[17px] font-semibold">
          Sources <span className="text-muted">{citations.length}</span>
        </h2>
        <p className="mt-0.5 text-xs text-muted">Original excerpts supporting the selected answer.</p>
      </div>
      {citations.length === 0 ? (
        <div className="flex flex-col items-center px-6 py-10 text-center text-muted">
          <FileSearch className="mb-2 size-5" aria-hidden />
          <p className="text-[13px]">Cited transcript excerpts appear here when an answer uses sources.</p>
        </div>
      ) : (
        <ol className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 pb-6">
          {citations.map((c) => {
            const active = c.number === activeNumber
            return (
              <li
                key={c.number}
                ref={(node) => {
                  if (node) refs.current.set(c.number, node)
                  else refs.current.delete(c.number)
                }}
                className={`rounded-xl border bg-surface p-4 ${active ? 'border-accent ring-1 ring-accent' : 'border-line'}`}
              >
                <div className="flex items-start gap-3">
                  <span className="grid size-5 shrink-0 place-items-center rounded bg-accent-soft text-[11px] font-semibold text-accent">
                    {c.number}
                  </span>
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{c.meeting_title}</p>
                    <p className="text-xs text-muted">
                      {formatDate(c.meeting_date)} · {c.speaker} · {formatMs(c.start_ms)}
                    </p>
                  </div>
                </div>
                <blockquote className="mt-3 whitespace-pre-line border-l-2 border-line pl-3 text-[13px] leading-relaxed">
                  “{c.excerpt}”
                </blockquote>
                <Link
                  to={`/meetings/${c.meeting_id}?turn=${c.turn_id}`}
                  className="mt-3 inline-flex items-center gap-1.5 text-[13px] font-medium text-accent"
                >
                  <ArrowRight className="size-3.5" aria-hidden />
                  Open transcript
                </Link>
              </li>
            )
          })}
        </ol>
      )}
      <p className="px-5 pb-5 text-xs text-muted">
        Excerpts are copied from the stored transcript, not from the model's answer.
      </p>
    </aside>
  )
}
