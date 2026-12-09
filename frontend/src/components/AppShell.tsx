import { AudioLines, FileText, FolderOpen, MessageSquare, Mic } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { isMeeting } from '../api/client'
import { useConfig, useMeetings } from '../api/queries'

function NavItem({
  to,
  icon,
  label,
  badge,
}: {
  to: string
  icon: ReactNode
  label: string
  badge?: number
}) {
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) =>
        `flex items-center gap-3 rounded-lg px-3 py-2.5 text-[15px] ${
          isActive ? 'bg-accent-soft font-semibold text-accent' : 'text-ink hover:bg-line/50'
        }`
      }
    >
      {icon}
      <span className="flex-1">{label}</span>
      {badge !== undefined && <span className="text-xs font-semibold">{badge}</span>}
    </NavLink>
  )
}

const TITLES: [RegExp, string][] = [
  [/^\/meetings\//, 'Meeting'],
  [/^\/assistant/, 'AI assistant'],
  [/^\/record/, 'Record meeting'],
]

export function AppShell() {
  const location = useLocation()
  const config = useConfig()
  const meetings = useMeetings()
  const recent = (meetings.data?.items ?? []).filter(isMeeting).slice(0, 4)
  const title = TITLES.find(([pattern]) => pattern.test(location.pathname))?.[1] ?? 'Meetings'
  const audio = config.data?.features.audio === true

  return (
    <div className="flex h-full">
      <aside className="flex w-[236px] shrink-0 flex-col border-r border-line bg-sidebar px-3.5 py-6">
        <Link to="/" className="mb-8 flex items-center gap-2.5 px-2.5">
          <span className="grid size-8 place-items-center rounded-lg bg-accent text-white">
            <AudioLines className="size-5" aria-hidden />
          </span>
          <span className="text-[21px] font-bold tracking-tight">MeetIQ</span>
        </Link>
        <p className="eyebrow mb-2 px-3">Workspace</p>
        <nav className="flex flex-col gap-1" aria-label="Main">
          <NavItem
            to="/"
            icon={<FolderOpen className="size-4" aria-hidden />}
            label="Meetings"
            badge={meetings.data?.total}
          />
          <NavItem
            to="/assistant"
            icon={<MessageSquare className="size-4" aria-hidden />}
            label="AI assistant"
          />
          {audio && (
            <NavItem to="/record" icon={<Mic className="size-4" aria-hidden />} label="Record meeting" />
          )}
        </nav>
        <p className="eyebrow mb-2 mt-8 px-3">Recent meetings</p>
        <div className="flex flex-col gap-0.5">
          {recent.length === 0 && <p className="px-3 text-xs text-muted">No meetings yet</p>}
          {recent.map((m) => (
            <Link
              key={m.id}
              to={`/meetings/${m.id}`}
              className="flex items-center gap-2.5 truncate rounded-md px-3 py-2 text-[13px] hover:bg-line/50"
            >
              <FileText className="size-3.5 shrink-0 text-muted" aria-hidden />
              <span className="truncate">{m.title}</span>
            </Link>
          ))}
        </div>
        <div className="mt-auto border-t border-line px-2.5 pt-4 text-xs text-muted">
          <p className="flex items-center gap-2 text-[13px]">
            <span className="size-1.5 rounded-full bg-accent" aria-hidden />
            Local workspace
          </p>
          <p className="mt-1.5 leading-relaxed">
            {config.data?.llm.configured
              ? `AI features use ${config.data.llm.model}.`
              : 'No AI provider configured. Import and transcripts still work.'}
          </p>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 shrink-0 items-center border-b border-line bg-surface px-8">
          <span className="text-[15px]">{title}</span>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
