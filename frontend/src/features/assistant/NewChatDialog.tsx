import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, MessageSquarePlus } from 'lucide-react'
import { useState } from 'react'
import { api, isMeeting, type Session } from '../../api/client'
import { keys } from '../../api/queries'
import { Dialog } from '../../components/Dialog'
import { ErrorState, Loading } from '../../components/States'
import { formatDate } from '../../lib/format'

export function NewChatDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (s: Session) => void }) {
  const queryClient = useQueryClient()
  const [mode, setMode] = useState<'all' | 'selected'>('all')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const meetings = useQuery({
    queryKey: [...keys.allMeetings, 'ready-picker'],
    queryFn: () => api.listMeetings({ limit: 100, offset: 0 }),
  })
  const ready = (meetings.data?.items ?? []).filter(isMeeting).filter((m) => m.status === 'ready')
  const create = useMutation({
    mutationFn: () =>
      api.createSession(mode === 'all' ? { type: 'all' } : { type: 'selected', meeting_ids: [...selected] }),
    onSuccess: (session) => {
      void queryClient.invalidateQueries({ queryKey: keys.sessions })
      onCreated(session)
    },
  })
  const toggle = (id: string) =>
    setSelected((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  const invalid = mode === 'selected' && selected.size === 0

  return (
    <Dialog
      title="New conversation"
      description="Choose which meetings the assistant may use. The scope is fixed once the chat is created."
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={invalid || create.isPending}
            onClick={() => create.mutate()}
          >
            {create.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <MessageSquarePlus className="size-4" aria-hidden />}
            Start conversation
          </button>
        </>
      }
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="sr-only">Conversation scope</legend>
        <label className="flex items-center gap-2.5 rounded-lg border border-line px-3 py-2.5">
          <input type="radio" name="scope" checked={mode === 'all'} onChange={() => setMode('all')} />
          <span>
            <span className="font-medium">All meetings</span>
            <span className="block text-xs text-muted">Every ready meeting in the workspace at the time of each question.</span>
          </span>
        </label>
        <label className="flex items-center gap-2.5 rounded-lg border border-line px-3 py-2.5">
          <input type="radio" name="scope" checked={mode === 'selected'} onChange={() => setMode('selected')} />
          <span>
            <span className="font-medium">Selected meetings</span>
            <span className="block text-xs text-muted">Only the meetings you pick below.</span>
          </span>
        </label>
      </fieldset>

      {mode === 'selected' && (
        <div className="mt-4">
          {meetings.isPending && <Loading label="Loading meetings…" />}
          {meetings.isError && <ErrorState error={meetings.error} title="Meetings could not be loaded" />}
          {meetings.data && ready.length === 0 && <p className="text-muted">No meetings are ready yet.</p>}
          <ul className="flex max-h-64 flex-col gap-1 overflow-y-auto">
            {ready.map((m) => (
              <li key={m.id}>
                <label className="flex items-center gap-2.5 rounded-md px-2 py-1.5 hover:bg-canvas">
                  <input type="checkbox" checked={selected.has(m.id)} onChange={() => toggle(m.id)} />
                  <span className="flex-1 truncate">{m.title}</span>
                  <span className="text-xs text-muted">{formatDate(m.meeting_date)}</span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      )}
      {create.isError && (
        <div className="mt-4">
          <ErrorState error={create.error} title="Conversation could not be created" />
        </div>
      )}
    </Dialog>
  )
}
