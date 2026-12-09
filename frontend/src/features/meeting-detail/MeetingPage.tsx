import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft, CalendarDays, Loader2, MessageSquare, RotateCw, Users } from 'lucide-react'
import { useMemo } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ApiError, api, isMeeting, type Turn } from '../../api/client'
import { keys, useConfig } from '../../api/queries'
import { NotFound } from '../../components/NotFound'
import { EmptyState, ErrorState, Loading } from '../../components/States'
import { SourceBadge, StatusBadge } from '../../components/StatusBadge'
import { formatDate } from '../../lib/format'
import { InsightsPanel } from './InsightsPanel'
import { TranscriptPanel } from './TranscriptPanel'

export function MeetingPage() {
  const { id = '' } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const config = useConfig()

  const meeting = useQuery({
    queryKey: keys.meeting(id),
    queryFn: () => api.getMeeting(id),
    refetchInterval: (q) => (q.state.data && q.state.data.status !== 'ready' && q.state.data.status !== 'failed' ? 2000 : false),
  })
  const status = meeting.data?.status
  const sourceAvailable = status !== undefined && status !== 'deleting'
  const transcript = useQuery({
    queryKey: keys.transcript(id),
    queryFn: () => api.getTranscript(id),
    enabled: sourceAvailable,
  })
  const insights = useQuery({
    queryKey: keys.insights(id),
    queryFn: () => api.getInsights(id),
    enabled: sourceAvailable,
    refetchInterval: (q) => (q.state.data?.status === 'generating' ? 3000 : false),
  })
  const retry = useMutation({ mutationFn: () => api.retryMeeting(id), onSettled: () => meeting.refetch() })
  const ask = useMutation({
    mutationFn: () => api.createSession({ type: 'selected', meeting_ids: [id] }),
    onSuccess: (session) => navigate(`/assistant/${session.id}`),
  })

  const turnsById = useMemo(
    () => new Map<string, Turn>((transcript.data?.items ?? []).map((t) => [t.id, t])),
    [transcript.data],
  )

  if (meeting.isPending) return <Loading label="Loading meeting…" />
  if (meeting.isError) {
    if (meeting.error instanceof ApiError && meeting.error.status === 404) return <NotFound />
    return (
      <div className="p-9">
        <ErrorState error={meeting.error} title="Meeting could not be loaded" onRetry={() => meeting.refetch()} />
      </div>
    )
  }
  const data = meeting.data
  if (!isMeeting(data)) {
    return (
      <EmptyState title="This meeting is being deleted">
        Its transcript and insights are no longer available. <Link className="text-accent" to="/">Back to meetings</Link>
      </EmptyState>
    )
  }

  const llmReady = config.data?.llm.configured === true
  const ready = data.status === 'ready'
  const aiDisabledReason = !llmReady
    ? 'No AI provider is configured on the server.'
    : !ready
      ? 'Available once the meeting is indexed.'
      : null

  return (
    <div className="mx-auto flex h-full max-w-[1240px] flex-col px-9 pb-6 pt-7">
      <Link to="/" className="inline-flex items-center gap-2 text-[13px] text-muted hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden />
        All meetings
      </Link>
      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-[30px] font-bold tracking-tight">{data.title}</h1>
            <StatusBadge status={data.status} />
            <SourceBadge source={data.source_type} />
          </div>
          <p className="mt-2 flex flex-wrap items-center gap-4 text-[13px] text-muted">
            <span className="inline-flex items-center gap-1.5">
              <CalendarDays className="size-4" aria-hidden />
              {formatDate(data.meeting_date)}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Users className="size-4" aria-hidden />
              {data.participants.join(', ') || 'No named speakers'}
            </span>
          </p>
        </div>
        <button
          type="button"
          className="btn-primary"
          disabled={aiDisabledReason !== null || ask.isPending}
          title={aiDisabledReason ?? undefined}
          onClick={() => ask.mutate()}
        >
          {ask.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <MessageSquare className="size-4" aria-hidden />}
          Ask about this meeting
        </button>
      </div>
      {ask.isError && (
        <div className="mt-3">
          <ErrorState error={ask.error} title="Could not start a conversation" />
        </div>
      )}
      {data.status === 'failed' && (
        <div role="alert" className="mt-4 flex items-center justify-between gap-3 rounded-lg bg-danger-soft px-4 py-3 text-danger">
          <span>The transcript was saved but could not be indexed, so it is not searchable yet.</span>
          <button type="button" className="btn-secondary" onClick={() => retry.mutate()} disabled={retry.isPending}>
            <RotateCw className={`size-3.5 ${retry.isPending ? 'animate-spin' : ''}`} aria-hidden />
            Retry indexing
          </button>
        </div>
      )}

      <div className="mt-6 grid min-h-0 flex-1 grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <div className="min-h-0 overflow-y-auto">
          {insights.isPending && <Loading label="Loading insights…" />}
          {insights.isError && (
            <ErrorState error={insights.error} title="Insights could not be loaded" onRetry={() => insights.refetch()} />
          )}
          {insights.data && (
            <InsightsPanel
              meetingId={id}
              insight={insights.data}
              turns={turnsById}
              canGenerate={aiDisabledReason === null}
              disabledReason={aiDisabledReason}
            />
          )}
        </div>
        <div className="flex min-h-[420px] flex-col lg:min-h-0">
          {transcript.isPending && <Loading label="Loading transcript…" />}
          {transcript.isError && (
            <ErrorState error={transcript.error} title="Transcript could not be loaded" onRetry={() => transcript.refetch()} />
          )}
          {transcript.data && <TranscriptPanel turns={transcript.data.items} selectedTurnId={params.get('turn')} />}
        </div>
      </div>
    </div>
  )
}
