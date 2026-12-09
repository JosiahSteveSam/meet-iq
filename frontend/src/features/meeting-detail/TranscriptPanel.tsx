import { useEffect, useRef } from 'react'
import type { Turn } from '../../api/client'
import { formatMs, plural } from '../../lib/format'

export function TranscriptPanel({ turns, selectedTurnId }: { turns: Turn[]; selectedTurnId: string | null }) {
  const refs = useRef(new Map<string, HTMLLIElement>())

  useEffect(() => {
    if (!selectedTurnId) return
    refs.current.get(selectedTurnId)?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [selectedTurnId, turns])

  return (
    <section className="card flex min-h-0 flex-col" aria-labelledby="transcript-heading">
      <div className="border-b border-line px-5 py-4">
        <h2 id="transcript-heading" className="text-[16px] font-semibold">
          Source transcript
        </h2>
        <p className="text-xs text-muted">Original dialogue · {plural(turns.length, 'turn')}</p>
      </div>
      <ol className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
        {turns.map((turn) => {
          const selected = turn.id === selectedTurnId
          return (
            <li
              key={turn.id}
              ref={(node) => {
                if (node) refs.current.set(turn.id, node)
                else refs.current.delete(turn.id)
              }}
              aria-current={selected ? 'true' : undefined}
              className={`rounded-lg border px-3 py-3 ${
                selected ? 'border-accent/40 bg-accent-soft' : 'border-transparent'
              }`}
            >
              <div className="flex items-baseline justify-between gap-3">
                <span className="font-semibold">{turn.speaker}</span>
                <span className="font-mono text-xs text-muted">{formatMs(turn.start_ms)}</span>
              </div>
              <p className="mt-1 whitespace-pre-line leading-relaxed">{turn.text}</p>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
