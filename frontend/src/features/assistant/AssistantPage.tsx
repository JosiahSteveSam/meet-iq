import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUp, FolderOpen, MessageSquare, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ApiError, api, type Exchange, type Message, type Page } from '../../api/client'
import { keys, useConfig } from '../../api/queries'
import { NotFound } from '../../components/NotFound'
import { EmptyState, ErrorState, Loading } from '../../components/States'
import { EvidencePanel } from './EvidencePanel'
import { MessageList, type PendingQuestion } from './MessageList'
import { NewChatDialog } from './NewChatDialog'
import { scopeLabel } from './scope'
import { SessionList } from './SessionList'

function Conversation({ sessionId }: { sessionId: string }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const config = useConfig()
  const session = useQuery({ queryKey: keys.session(sessionId), queryFn: () => api.getSession(sessionId) })
  const messages = useQuery({ queryKey: keys.messages(sessionId), queryFn: () => api.listMessages(sessionId) })
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState<PendingQuestion | null>(null)
  const [selection, setSelection] = useState<{ id: string; citation: number | null } | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  const send = useMutation({
    mutationFn: (q: PendingQuestion) => api.sendMessage(sessionId, q.clientId, q.content),
    onSuccess: (exchange: Exchange) => {
      queryClient.setQueryData<Page<Message>>(keys.messages(sessionId), (page) => {
        const items = (page?.items ?? []).filter((m) => m.id !== exchange.user.id && m.id !== exchange.assistant.id)
        items.push(exchange.user, exchange.assistant)
        return { items, total: items.length, limit: page?.limit ?? 200, offset: 0 }
      })
      setPending(null)
      setSelection({ id: exchange.assistant.id, citation: null })
      void queryClient.invalidateQueries({ queryKey: keys.sessions })
    },
    // Keep the question and its client ID so a retry is idempotent on the server.
    onError: (error, q) => setPending({ ...q, error }),
  })

  const items = useMemo(() => messages.data?.items ?? [], [messages.data])
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [items.length, pending])

  const lastAssistant = [...items].reverse().find((m) => m.role === 'assistant' && m.status === 'ready')
  const selectedId = selection?.id ?? lastAssistant?.id ?? null
  const selectedMessage = items.find((m) => m.id === selectedId)
  const remove = useMutation({
    mutationFn: () => api.deleteSession(sessionId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: keys.sessions })
      navigate('/assistant')
    },
  })

  if (session.isError && session.error instanceof ApiError && session.error.status === 404) return <NotFound />
  if (session.isPending) return <Loading label="Loading conversation…" />
  if (session.isError) return <ErrorState error={session.error} title="Conversation could not be loaded" onRetry={() => session.refetch()} />

  const s = session.data
  const maxChars = config.data?.limits.question_max_chars ?? 2000
  const llmReady = config.data?.llm.configured === true
  const noSources = s.available_meeting_ids.length === 0
  const blocked = !llmReady
    ? 'No AI provider is configured on the server, so questions cannot be answered.'
    : noSources
      ? 'None of the meetings in this conversation are available. They may have been deleted or are not indexed yet.'
      : null

  const submit = (event?: FormEvent) => {
    event?.preventDefault()
    const content = draft.trim()
    if (!content || send.isPending || pending || blocked) return
    const question = { clientId: crypto.randomUUID(), content, error: null }
    setPending(question)
    setDraft('')
    send.mutate(question)
  }
  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) submit()
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1">
      <section className="flex min-w-0 flex-1 flex-col" aria-label="Conversation">
        <header className="flex items-start justify-between gap-3 border-b border-line px-6 py-4">
          <div className="min-w-0">
            <h1 className="truncate text-[16px] font-semibold">{s.title}</h1>
            <p className="flex items-center gap-1.5 text-xs text-muted">
              <FolderOpen className="size-3.5" aria-hidden />
              {scopeLabel(s)} · {s.available_meeting_ids.length} available
            </p>
          </div>
          <button
            type="button"
            className="btn-icon"
            aria-label="Delete conversation"
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
          >
            <Trash2 className="size-4" aria-hidden />
          </button>
        </header>
        {remove.isError && (
          <div className="px-6 pt-3">
            <ErrorState error={remove.error} title="Delete failed" />
          </div>
        )}

        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
          {messages.isPending && <Loading label="Loading messages…" />}
          {messages.isError && <ErrorState error={messages.error} title="Messages could not be loaded" onRetry={() => messages.refetch()} />}
          {messages.data && items.length === 0 && !pending && (
            <EmptyState icon={<MessageSquare className="size-5" aria-hidden />} title="Ask about your meetings">
              Questions are answered only from transcript evidence, with numbered sources you can open.
            </EmptyState>
          )}
          <MessageList
            messages={items}
            pending={pending}
            selectedId={selectedId}
            activeNumber={selection?.citation ?? null}
            onSelect={(id, citation) => setSelection({ id, citation })}
            onRetry={() => {
              if (!pending) return
              const retry = { ...pending, error: null }
              setPending(retry)
              send.mutate(retry)
            }}
            showDiagnostics={config.data?.features.retrieval_inspector === true}
          />
          <div ref={bottom} />
        </div>

        <form onSubmit={submit} className="border-t border-line px-6 pb-3 pt-3">
          {blocked && <p className="mb-2 text-[13px] text-muted">{blocked}</p>}
          <div className="flex items-end gap-2 rounded-xl border border-line bg-surface px-3 py-2 focus-within:border-accent">
            <label htmlFor="question" className="sr-only">
              Question
            </label>
            <textarea
              id="question"
              rows={1}
              className="max-h-40 min-h-9 flex-1 resize-none bg-transparent py-1.5 outline-none"
              placeholder={items.length ? 'Ask a follow-up question…' : 'Ask a question about these meetings…'}
              value={draft}
              maxLength={maxChars}
              disabled={blocked !== null}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) e.preventDefault()
                onKey(e)
              }}
            />
            <button
              type="submit"
              className="btn-primary px-2.5"
              aria-label="Send question"
              disabled={!draft.trim() || pending !== null || blocked !== null}
            >
              <ArrowUp className="size-4" aria-hidden />
            </button>
          </div>
          <p className="mt-1.5 text-center text-xs text-muted">
            Answers are based on your transcripts. Verify important details in the sources.
          </p>
        </form>
      </section>
      <EvidencePanel
        citations={selectedMessage?.status === 'ready' ? selectedMessage.citations : []}
        activeNumber={selection?.id === selectedId ? (selection?.citation ?? null) : null}
      />
    </div>
  )
}

export function AssistantPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const [creating, setCreating] = useState(false)
  return (
    <div className="flex h-full min-h-0">
      <SessionList onNew={() => setCreating(true)} />
      {sessionId ? (
        <Conversation key={sessionId} sessionId={sessionId} />
      ) : (
        <div className="flex-1">
          <EmptyState icon={<MessageSquare className="size-5" aria-hidden />} title="Ask questions across your meetings">
            <button type="button" className="btn-primary mt-3" onClick={() => setCreating(true)}>
              Start a conversation
            </button>
          </EmptyState>
        </div>
      )}
      {creating && (
        <NewChatDialog
          onClose={() => setCreating(false)}
          onCreated={(s) => {
            setCreating(false)
            navigate(`/assistant/${s.id}`)
          }}
        />
      )}
    </div>
  )
}
