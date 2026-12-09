import { useQuery } from '@tanstack/react-query'
import { api, type MeetingItem, type Page } from './client'

export const keys = {
  config: ['config'] as const,
  meetings: (q = '', offset = 0) => ['meetings', q, offset] as const,
  allMeetings: ['meetings'] as const,
  meeting: (id: string) => ['meeting', id] as const,
  transcript: (id: string) => ['transcript', id] as const,
  insights: (id: string) => ['insights', id] as const,
  sessions: ['sessions'] as const,
  session: (id: string) => ['session', id] as const,
  messages: (id: string) => ['messages', id] as const,
}

const BUSY = new Set(['indexing', 'deleting'])

export function useConfig() {
  return useQuery({ queryKey: keys.config, queryFn: api.getConfig, staleTime: 60_000 })
}

/** Meetings page; polls while any listed meeting is indexing or being deleted. */
export function useMeetings(q = '', offset = 0, limit = 20) {
  return useQuery({
    queryKey: keys.meetings(q, offset),
    queryFn: () => api.listMeetings({ q: q || undefined, offset, limit }),
    refetchInterval: (query) => {
      const page = query.state.data as Page<MeetingItem> | undefined
      return page?.items.some((m) => BUSY.has(m.status)) ? 2000 : false
    },
  })
}
