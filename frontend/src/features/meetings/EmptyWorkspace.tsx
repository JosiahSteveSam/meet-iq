import { useMutation, useQueryClient } from '@tanstack/react-query'
import { FolderOpen, Loader2, Play, ShieldCheck, Upload } from 'lucide-react'
import { api } from '../../api/client'
import { keys } from '../../api/queries'
import { ErrorState } from '../../components/States'

export function PrivacyNote({ title }: { title: string }) {
  return (
    <div className="flex gap-3 rounded-xl border border-line bg-accent-soft/50 px-5 py-4 text-left">
      <ShieldCheck className="mt-0.5 size-4 shrink-0 text-ink" aria-hidden />
      <div>
        <p className="font-semibold">{title}</p>
        <p className="mt-0.5 text-[13px] text-muted">
          Meeting data is stored locally. AI features send selected transcript evidence to the
          configured provider. Deleting a meeting removes it from future retrieval.
        </p>
      </div>
    </div>
  )
}

function useLoadDemo() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: api.loadDemo,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.allMeetings }),
  })
}

export function EmptyWorkspace({ onImport }: { onImport: () => void }) {
  const demo = useLoadDemo()
  return (
    <div className="mx-auto flex max-w-lg flex-col items-center px-6 pt-28 text-center">
      <div className="mb-5 grid size-13 place-items-center rounded-lg border border-line bg-surface text-muted">
        <FolderOpen className="size-5" aria-hidden />
      </div>
      <h1 className="text-[30px] font-bold tracking-tight">Start with a meeting</h1>
      <p className="mt-2 text-muted">
        Import a transcript or explore a fictional project to see how MeetIQ connects discussions,
        decisions and action items.
      </p>
      <div className="mt-6 flex gap-2.5">
        <button type="button" className="btn-primary" onClick={onImport}>
          <Upload className="size-4" aria-hidden />
          Import transcript
        </button>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => demo.mutate()}
          disabled={demo.isPending}
        >
          {demo.isPending ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <Play className="size-4" aria-hidden />
          )}
          {demo.isPending ? 'Loading sample meetings…' : 'Load sample meetings'}
        </button>
      </div>
      {demo.isError && (
        <div className="mt-4 w-full">
          <ErrorState error={demo.error} title="Sample meetings could not be loaded" />
        </div>
      )}
      <div className="mt-8 w-full">
        <PrivacyNote title="Your workspace is local" />
      </div>
    </div>
  )
}
