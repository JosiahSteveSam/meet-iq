import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Check, Loader2, Sparkles } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api, type Insight, type Turn } from '../../api/client'
import { keys } from '../../api/queries'
import { EmptyState, ErrorState } from '../../components/States'
import { Badge } from '../../components/StatusBadge'
import { formatDate, formatMs } from '../../lib/format'

type Tone = 'ok' | 'neutral' | 'bad' | 'warn'
const DECISION_TONE: Record<string, Tone> = {
  agreed: 'ok',
  proposed: 'warn',
  reversed: 'bad',
  unclear: 'neutral',
}
const FAILURES: Record<string, string> = {
  INVALID_MODEL_OUTPUT: 'The model did not return valid, source-linked insights.',
  PROVIDER_RATE_LIMITED: 'The AI provider is rate limiting requests.',
  PROVIDER_TIMEOUT: 'The AI provider did not respond in time.',
  PROVIDER_AUTH_FAILED: 'The AI provider rejected the configured credentials.',
  INTERNAL_ERROR: 'Generation was interrupted.',
}

function Sources({ ids, turns }: { ids: string[]; turns: Map<string, Turn> }) {
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1 align-middle">
      {ids.map((id) => {
        const turn = turns.get(id)
        return (
          <Link
            key={id}
            to={`?turn=${id}`}
            replace
            className="rounded border border-accent/30 bg-accent-soft px-1.5 font-mono text-[11px] text-accent hover:bg-accent hover:text-white"
            aria-label={turn ? `Source: ${turn.speaker} at ${formatMs(turn.start_ms)}` : 'Source turn'}
          >
            {turn ? formatMs(turn.start_ms) : 'source'}
          </Link>
        )
      })}
    </span>
  )
}

function Section({ title, meta, children }: { title: string; meta?: string; children: ReactNode }) {
  return (
    <section className="border-t border-line px-5 py-4 first:border-t-0">
      <div className="mb-2 flex items-baseline justify-between">
        <h3 className="font-semibold">{title}</h3>
        {meta && <span className="text-xs text-muted">{meta}</span>}
      </div>
      {children}
    </section>
  )
}

function None({ children }: { children: ReactNode }) {
  return <p className="text-muted">{children}</p>
}

export function InsightsPanel({
  meetingId,
  insight,
  turns,
  canGenerate,
  disabledReason,
}: {
  meetingId: string
  insight: Insight
  turns: Map<string, Turn>
  canGenerate: boolean
  disabledReason: string | null
}) {
  const queryClient = useQueryClient()
  const generate = useMutation({
    mutationFn: () => api.generateInsights(meetingId),
    onSuccess: (data) => queryClient.setQueryData(keys.insights(meetingId), data),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: keys.insights(meetingId) })
      void queryClient.invalidateQueries({ queryKey: keys.meeting(meetingId) })
    },
  })
  const busy = generate.isPending || insight.status === 'generating'
  const content = insight.content
  const hasContent = content !== null && content !== undefined

  const button = (
    <button
      type="button"
      className={hasContent ? 'btn-secondary' : 'btn-primary'}
      disabled={!canGenerate || busy}
      title={disabledReason ?? undefined}
      onClick={() => generate.mutate()}
    >
      {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Sparkles className="size-4" aria-hidden />}
      {busy ? 'Generating…' : hasContent ? 'Regenerate insights' : 'Generate insights'}
    </button>
  )

  return (
    <section className="card" aria-labelledby="insights-heading">
      <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <h2 id="insights-heading" className="text-[16px] font-semibold">
            Meeting insights
          </h2>
          {insight.generated_at && (
            <p className="text-xs text-muted">
              Generated from the transcript{insight.model_id ? ` by ${insight.model_id}` : ''}
            </p>
          )}
        </div>
        {button}
      </div>

      {generate.isError && (
        <div className="px-5 pt-4">
          <ErrorState error={generate.error} title="Insights could not be generated" />
        </div>
      )}
      {disabledReason && !hasContent && <p className="px-5 pt-4 text-[13px] text-muted">{disabledReason}</p>}

      {!hasContent && insight.status === 'failed' && !generate.isError && (
        <div className="px-5 pt-4">
          <div role="alert" className="flex gap-2 rounded-lg bg-danger-soft px-4 py-3 text-danger">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
            <span>
              {FAILURES[insight.error_code ?? ''] ?? 'Insight generation failed.'} You can try again.
            </span>
          </div>
        </div>
      )}

      {!hasContent && !busy && (
        <EmptyState icon={<Sparkles className="size-5" aria-hidden />} title="No insights yet">
          Generate a summary, decisions, action items, blockers and open questions. Every item links
          to the transcript turns it came from.
        </EmptyState>
      )}
      {!hasContent && busy && (
        <div role="status" className="flex items-center justify-center gap-2 px-5 py-12 text-muted">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Reading the transcript…
        </div>
      )}

      {hasContent && (
        <div>
          {insight.status === 'partial' && (
            <div role="note" className="mx-5 mt-4 flex gap-2 rounded-lg bg-warn-soft px-4 py-3 text-warn">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
              <span>
                Partial: these insights cover the first {content.coverage.processed_turns} of{' '}
                {content.coverage.total_turns} turns. Later discussion is not included.
              </span>
            </div>
          )}
          <Section title="Summary">
            {content.summary ? (
              <p className="leading-relaxed">
                {content.summary.text}
                <Sources ids={content.summary.turn_ids} turns={turns} />
              </p>
            ) : (
              <None>No summary was produced.</None>
            )}
            {content.topics.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {content.topics.map((topic) => (
                  <Link
                    key={topic.label}
                    to={`?turn=${topic.turn_ids[0]}`}
                    replace
                    className="rounded-md border border-line px-2 py-0.5 text-xs hover:border-accent"
                  >
                    {topic.label}
                  </Link>
                ))}
              </div>
            )}
          </Section>

          <Section
            title="Decisions"
            meta={`${content.decisions.filter((d) => d.status === 'agreed').length} agreed`}
          >
            {content.decisions.length === 0 && <None>No decisions identified.</None>}
            <ul className="flex flex-col gap-2">
              {content.decisions.map((decision, i) => (
                <li key={i} className="flex items-start gap-2.5">
                  <Check className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
                  <span className="flex-1">
                    {decision.text}
                    <Sources ids={decision.turn_ids} turns={turns} />
                  </span>
                  <Badge tone={DECISION_TONE[decision.status] ?? 'neutral'}>
                    {decision.status[0].toUpperCase() + decision.status.slice(1)}
                  </Badge>
                </li>
              ))}
            </ul>
          </Section>

          <Section title="Action items" meta={`${content.action_items.length} identified`}>
            {content.action_items.length === 0 && <None>No action items identified.</None>}
            <ul className="flex flex-col gap-3">
              {content.action_items.map((action, i) => (
                <li key={i} className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-medium">
                      {action.task}
                      <Sources ids={action.turn_ids} turns={turns} />
                    </p>
                    <p className="text-xs text-muted">
                      {action.due_date
                        ? `Due ${formatDate(action.due_date)}`
                        : action.due_text
                          ? 'Due date not resolved'
                          : 'Due date not specified'}
                      {action.due_text && ` · “${action.due_text}”`}
                    </p>
                  </div>
                  <Badge tone={action.owner ? 'neutral' : 'warn'}>{action.owner ?? 'Owner not specified'}</Badge>
                </li>
              ))}
            </ul>
          </Section>

          <Section title="Blockers">
            {content.blockers.length === 0 && <None>No blockers identified.</None>}
            <ul className="flex list-disc flex-col gap-1.5 pl-5">
              {content.blockers.map((item, i) => (
                <li key={i}>
                  {item.text}
                  <Sources ids={item.turn_ids} turns={turns} />
                </li>
              ))}
            </ul>
          </Section>

          <Section title="Open questions">
            {content.open_questions.length === 0 && <None>No open questions identified.</None>}
            <ul className="flex list-disc flex-col gap-1.5 pl-5">
              {content.open_questions.map((item, i) => (
                <li key={i}>
                  {item.text}
                  <Sources ids={item.turn_ids} turns={turns} />
                </li>
              ))}
            </ul>
          </Section>
        </div>
      )}
    </section>
  )
}
