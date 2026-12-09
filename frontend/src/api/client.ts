/**
 * Typed client for the MeetIQ API. All resource types come from the generated OpenAPI schema
 * (`npm run gen:api`); nothing here duplicates server business rules.
 */
import type { components } from './schema'

type Schemas = components['schemas']
export type Meeting = Schemas['MeetingOut']
export type MeetingLifecycle = Schemas['LifecycleOut']
export type MeetingItem = Meeting | MeetingLifecycle
export type UploadOutcome = Schemas['UploadOutcome']
export type UploadResult = Schemas['UploadResult']
export type DemoResult = Schemas['DemoResult']
export type Turn = Schemas['TurnOut']
export type Insight = Schemas['InsightOut']
export type InsightsContent = Schemas['InsightsContent']
export type Session = Schemas['SessionOut']
export type Message = Schemas['MessageOut']
export type Citation = Schemas['CitationOut']
export type Exchange = Schemas['ExchangeOut']
export type AppConfig = Schemas['ConfigOut']
export type ErrorBody = Schemas['ErrorBody']
export type Page<T> = { items: T[]; total: number; limit: number; offset: number }
export type UploadMetadata = { title?: string | null; meeting_date?: string | null }
export type Scope = Schemas['ScopeIn']
export type TranscriptDraft = Schemas['TranscriptDraft']
export type DraftTurn = Schemas['DraftTurn']
export type DraftMeeting = Schemas['DraftMeetingIn']

const BASE = '/api/v1'

export class ApiError extends Error {
  readonly code: string
  readonly retryable: boolean
  readonly details: Record<string, unknown>
  readonly status: number
  readonly requestId: string | null

  constructor(status: number, body: Partial<ErrorBody> | null, requestId: string | null) {
    super(body?.message ?? `Request failed (${status}).`)
    this.name = 'ApiError'
    this.status = status
    this.code = body?.code ?? (status === 0 ? 'NETWORK_ERROR' : 'UNKNOWN_ERROR')
    this.retryable = body?.retryable ?? status === 0
    this.details = (body?.details as Record<string, unknown> | undefined) ?? {}
    this.requestId = requestId
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, init)
  } catch {
    throw new ApiError(0, { message: 'Could not reach the MeetIQ server.' }, null)
  }
  const requestId = response.headers.get('X-Request-ID')
  if (!response.ok) {
    let body: Partial<ErrorBody> | null = null
    try {
      const parsed = (await response.json()) as { error?: Partial<ErrorBody> }
      body = parsed.error ?? null
    } catch {
      body = null
    }
    throw new ApiError(response.status, body, requestId)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

/** Fetch every page of a list endpoint so long transcripts and chats are never silently cut. */
async function requestAll<T>(path: string, pageSize: number): Promise<Page<T>> {
  const page = (offset: number) => request<Page<T>>(`${path}?limit=${pageSize}&offset=${offset}`)
  const first = await page(0)
  const items = [...first.items]
  while (items.length < first.total) {
    const next = await page(items.length)
    if (next.items.length === 0) break // the list shrank while paging
    items.push(...next.items)
  }
  return { items, total: first.total, limit: items.length, offset: 0 }
}

function json(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  }
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export function isMeeting(item: MeetingItem): item is Meeting {
  return 'title' in item
}

export const api = {
  getConfig: () => request<AppConfig>('/config'),

  listMeetings: (params: { q?: string; limit?: number; offset?: number } = {}) =>
    request<Page<MeetingItem>>(`/meetings${query(params)}`),
  getMeeting: (id: string) => request<MeetingItem>(`/meetings/${id}`),
  uploadMeetings: (files: File[], metadata: UploadMetadata[]) => {
    const form = new FormData()
    for (const file of files) form.append('files', file)
    form.append('metadata', JSON.stringify(metadata))
    return request<UploadResult>('/meetings/upload', { method: 'POST', body: form })
  },
  loadDemo: () => request<DemoResult>('/meetings/demo', { method: 'POST' }),
  retryMeeting: (id: string) => request<MeetingItem>(`/meetings/${id}/retry`, { method: 'POST' }),
  transcribeAudio: (file: Blob, filename: string) => {
    const form = new FormData()
    form.append('file', file, filename)
    form.append('consent', 'true')
    return request<TranscriptDraft>('/audio/transcribe', { method: 'POST', body: form })
  },
  saveDraft: (draft: DraftMeeting) => request<Meeting>('/meetings', json('POST', draft)),
  deleteMeeting: (id: string) => request<void>(`/meetings/${id}`, { method: 'DELETE' }),
  getTranscript: (id: string) => requestAll<Turn>(`/meetings/${id}/transcript`, 1000),

  getInsights: (id: string) => request<Insight>(`/meetings/${id}/insights`),
  generateInsights: (id: string) =>
    request<Insight>(`/meetings/${id}/insights/generate`, { method: 'POST' }),

  listSessions: () => request<Page<Session>>('/chat/sessions?limit=100'),
  createSession: (scope: Scope, title?: string) =>
    request<Session>('/chat/sessions', json('POST', { scope, title })),
  getSession: (id: string) => request<Session>(`/chat/sessions/${id}`),
  listMessages: (id: string) => requestAll<Message>(`/chat/sessions/${id}/messages`, 200),
  sendMessage: (id: string, clientMessageId: string, content: string) =>
    request<Exchange>(
      `/chat/sessions/${id}/messages`,
      json('POST', { client_message_id: clientMessageId, content }),
    ),
  deleteSession: (id: string) => request<void>(`/chat/sessions/${id}`, { method: 'DELETE' }),
}
