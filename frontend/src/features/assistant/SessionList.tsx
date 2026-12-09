import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { api } from '../../api/client'
import { keys } from '../../api/queries'
import { ErrorState, Loading } from '../../components/States'
import { scopeLabel } from './scope'

export function SessionList({ onNew }: { onNew: () => void }) {
  const sessions = useQuery({ queryKey: keys.sessions, queryFn: api.listSessions })
  return (
    <nav aria-label="Conversations" className="flex w-[210px] shrink-0 flex-col border-r border-line px-3 py-5">
      <button type="button" className="btn-primary mx-1 justify-center" onClick={onNew}>
        <Plus className="size-4" aria-hidden />
        New conversation
      </button>
      <h2 className="mx-2 mb-2 mt-6 font-semibold">Conversations</h2>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {sessions.isPending && <Loading label="Loading…" />}
        {sessions.isError && <ErrorState error={sessions.error} onRetry={() => sessions.refetch()} />}
        {sessions.data?.items.length === 0 && <p className="mx-2 text-[13px] text-muted">No conversations yet.</p>}
        <ul className="flex flex-col gap-1">
          {sessions.data?.items.map((s) => (
            <li key={s.id}>
              <NavLink
                to={`/assistant/${s.id}`}
                className={({ isActive }) =>
                  `block rounded-lg px-2.5 py-2 ${isActive ? 'bg-accent-soft text-accent' : 'hover:bg-canvas'}`
                }
              >
                <span className="block truncate font-medium">{s.title}</span>
                <span className="block truncate text-xs text-muted">{scopeLabel(s)}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      </div>
      <p className="mx-2 mt-4 text-xs text-muted">Conversation scope is fixed when a chat is created.</p>
    </nav>
  )
}
