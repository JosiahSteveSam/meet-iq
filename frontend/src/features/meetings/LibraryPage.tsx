import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, FileText, Plus, RotateCw, Search, Trash2, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, isMeeting, type Meeting, type MeetingItem } from '../../api/client'
import { keys, useMeetings } from '../../api/queries'
import { Dialog } from '../../components/Dialog'
import { EmptyState, ErrorState, Loading } from '../../components/States'
import { errorText } from '../../lib/errors'
import { SourceBadge, StatusBadge } from '../../components/StatusBadge'
import { formatDate, plural } from '../../lib/format'
import { EmptyWorkspace, PrivacyNote } from './EmptyWorkspace'
import { UploadDialog } from './UploadDialog'

const PAGE_SIZE = 20

function useMeetingAction(action: (id: string) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: action,
    onSettled: () => queryClient.invalidateQueries({ queryKey: keys.allMeetings }),
  })
}

function DeleteDialog({ meeting, onClose }: { meeting: Meeting; onClose: () => void }) {
  const remove = useMeetingAction(api.deleteMeeting)
  return (
    <Dialog
      title="Delete meeting?"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn-danger"
            disabled={remove.isPending}
            onClick={() => remove.mutate(meeting.id, { onSuccess: onClose })}
          >
            <Trash2 className="size-4" aria-hidden />
            {remove.isPending ? 'Deleting…' : 'Delete meeting'}
          </button>
        </>
      }
    >
      <p>
        <span className="font-semibold">{meeting.title}</span> and its transcript, search index and
        insights will be permanently removed. Assistant answers that cite it will be redacted.
      </p>
      {remove.isError && (
        <div className="mt-4">
          <ErrorState error={remove.error} title="Delete failed" />
        </div>
      )}
    </Dialog>
  )
}

function MeetingRow({ item, onDelete }: { item: MeetingItem; onDelete: (m: Meeting) => void }) {
  const retry = useMeetingAction(api.retryMeeting)
  if (!isMeeting(item)) {
    return (
      <tr className="border-t border-line text-muted">
        <td className="px-4 py-4" colSpan={4}>
          Meeting being removed
          {item.error_code && <span className="ml-2 text-danger">Cleanup failed; retry delete.</span>}
        </td>
        <td className="px-4 py-4">
          <StatusBadge status={item.status} />
        </td>
        <td />
      </tr>
    )
  }
  const speakers = item.participants.length
  return (
    <tr className="group border-t border-line hover:bg-canvas/60">
      <td className="px-4 py-3.5">
        <Link to={`/meetings/${item.id}`} className="flex items-center gap-3">
          <span className="grid size-8 shrink-0 place-items-center rounded-md border border-line bg-canvas text-muted">
            <FileText className="size-4" aria-hidden />
          </span>
          <span className="min-w-0">
            <span className="block truncate font-semibold group-hover:text-accent">{item.title}</span>
            <span className="block truncate text-xs text-muted">
              {plural(item.turn_count, 'turn')}
              {item.source_filename ? ` · ${item.source_filename}` : ''}
            </span>
          </span>
        </Link>
      </td>
      <td className="px-4 py-3.5 whitespace-nowrap">{formatDate(item.meeting_date)}</td>
      <td className="px-4 py-3.5 whitespace-nowrap">
        <span className="inline-flex items-center gap-1.5" title={item.participants.join(', ')}>
          <Users className="size-4 text-muted" aria-hidden />
          {plural(speakers, 'speaker')}
        </span>
      </td>
      <td className="px-4 py-3.5">
        <SourceBadge source={item.source_type} />
      </td>
      <td className="px-4 py-3.5">
        <div className="flex items-center gap-2">
          <StatusBadge status={item.status} />
          {item.status === 'failed' && (
            <button
              type="button"
              className="inline-flex items-center gap-1 text-xs font-medium text-accent disabled:opacity-50"
              onClick={() => retry.mutate(item.id)}
              disabled={retry.isPending}
            >
              <RotateCw className={`size-3 ${retry.isPending ? 'animate-spin' : ''}`} aria-hidden />
              Retry
            </button>
          )}
        </div>
        {retry.isError && <p className="mt-1 text-xs text-danger">{errorText(retry.error)}</p>}
      </td>
      <td className="px-3 py-3.5">
        <div className="flex items-center justify-end gap-1">
          <button
            type="button"
            className="btn-icon opacity-0 group-hover:opacity-100 focus:opacity-100"
            onClick={() => onDelete(item)}
            aria-label={`Delete ${item.title}`}
          >
            <Trash2 className="size-4" aria-hidden />
          </button>
          <Link to={`/meetings/${item.id}`} className="btn-icon" aria-label={`Open ${item.title}`}>
            <ChevronRight className="size-4" aria-hidden />
          </Link>
        </div>
      </td>
    </tr>
  )
}

export function LibraryPage() {
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const offset = Number(params.get('offset') ?? 0) || 0
  const [search, setSearch] = useState(q)
  const [importing, setImporting] = useState(false)
  const [deleting, setDeleting] = useState<Meeting | null>(null)
  const meetings = useMeetings(q, offset, PAGE_SIZE)

  useEffect(() => {
    const handle = window.setTimeout(() => {
      if (search.trim() === q) return
      const next = new URLSearchParams()
      if (search.trim()) next.set('q', search.trim())
      setParams(next, { replace: true })
    }, 250)
    return () => window.clearTimeout(handle)
  }, [search, q, setParams])

  const page = meetings.data
  const showEmptyWorkspace = page && page.total === 0 && !q && offset === 0

  if (showEmptyWorkspace) {
    return (
      <>
        <EmptyWorkspace onImport={() => setImporting(true)} />
        {importing && <UploadDialog onClose={() => setImporting(false)} />}
      </>
    )
  }

  const goTo = (nextOffset: number) => {
    const next = new URLSearchParams(params)
    if (nextOffset > 0) next.set('offset', String(nextOffset))
    else next.delete('offset')
    setParams(next)
  }

  return (
    <div className="mx-auto max-w-[1180px] px-9 py-9">
      <div className="flex items-start justify-between gap-6">
        <div>
          <p className="eyebrow">Workspace</p>
          <h1 className="mt-2 text-[30px] font-bold tracking-tight">Meetings</h1>
          <p className="mt-1.5 text-muted">Browse and manage your transcripts and meeting insights.</p>
        </div>
        <button type="button" className="btn-primary" onClick={() => setImporting(true)}>
          <Plus className="size-4" aria-hidden />
          Import transcript
        </button>
      </div>

      <div className="mt-7 flex items-center justify-between gap-4">
        <label className="relative w-[300px]">
          <span className="sr-only">Search meetings by title</span>
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
          <input
            className="input pl-9"
            placeholder="Search meetings…"
            value={search}
            maxLength={200}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <span className="text-[13px] text-muted">Newest first</span>
      </div>

      <div className="card mt-4 overflow-hidden">
        {meetings.isPending && <Loading label="Loading meetings…" />}
        {meetings.isError && (
          <div className="p-4">
            <ErrorState error={meetings.error} title="Meetings could not be loaded" onRetry={() => meetings.refetch()} />
          </div>
        )}
        {page && page.items.length === 0 && (
          <EmptyState icon={<Search className="size-5" aria-hidden />} title="No meetings match">
            No meeting title contains “{q}”.
          </EmptyState>
        )}
        {page && page.items.length > 0 && (
          <table className="w-full text-left">
            <thead className="bg-canvas/70 text-xs text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Meeting</th>
                <th className="px-4 py-3 font-medium">Date</th>
                <th className="px-4 py-3 font-medium">Participants</th>
                <th className="px-4 py-3 font-medium">Source</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="w-24" aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {page.items.map((item) => (
                <MeetingRow key={item.id} item={item} onDelete={setDeleting} />
              ))}
            </tbody>
          </table>
        )}
        {page && page.total > 0 && (
          <div className="flex items-center justify-between border-t border-line px-4 py-3 text-[13px] text-muted">
            <span>
              Showing {page.items.length} of {plural(page.total, 'meeting')}
            </span>
            {page.total > PAGE_SIZE && (
              <div className="flex gap-2">
                <button type="button" className="btn-secondary py-1" disabled={offset === 0} onClick={() => goTo(Math.max(0, offset - PAGE_SIZE))}>
                  Previous
                </button>
                <button type="button" className="btn-secondary py-1" disabled={offset + PAGE_SIZE >= page.total} onClick={() => goTo(offset + PAGE_SIZE)}>
                  Next
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="mt-5">
        <PrivacyNote title="Your transcripts stay in your workspace" />
      </div>

      {importing && <UploadDialog onClose={() => setImporting(false)} />}
      {deleting && <DeleteDialog meeting={deleting} onClose={() => setDeleting(null)} />}
    </div>
  )
}
