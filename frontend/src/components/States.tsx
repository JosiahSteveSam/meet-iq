import { AlertTriangle, Loader2, RotateCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { ApiError } from '../api/client'
import { errorText } from '../lib/errors'

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 px-4 py-10 text-muted justify-center">
      <Loader2 className="size-4 animate-spin" aria-hidden />
      <span>{label}</span>
    </div>
  )
}

export function ErrorState({
  error,
  title = 'Could not load this',
  onRetry,
}: {
  error: unknown
  title?: string
  onRetry?: () => void
}) {
  const requestId = error instanceof ApiError ? error.requestId : null
  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger-soft px-4 py-3">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-danger">{title}</p>
          <p className="mt-0.5 text-ink">{errorText(error)}</p>
          {requestId && <p className="mt-1 text-xs text-muted">Request ID: {requestId}</p>}
        </div>
        {onRetry && (
          <button type="button" className="btn-secondary shrink-0" onClick={onRetry}>
            <RotateCw className="size-3.5" aria-hidden />
            Retry
          </button>
        )}
      </div>
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  children,
}: {
  icon?: ReactNode
  title: string
  children?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      {icon && (
        <div className="mb-4 grid size-12 place-items-center rounded-lg border border-line bg-surface text-muted">
          {icon}
        </div>
      )}
      <p className="text-[15px] font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-md text-muted">{children}</div>}
    </div>
  )
}
