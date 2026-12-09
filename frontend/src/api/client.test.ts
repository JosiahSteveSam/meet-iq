import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './client'

function pager(total: number) {
  const calls: URL[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      const url = new URL(input, 'http://test')
      calls.push(url)
      const limit = Number(url.searchParams.get('limit'))
      const offset = Number(url.searchParams.get('offset') ?? 0)
      const count = Math.max(0, Math.min(limit, total - offset))
      const items = Array.from({ length: count }, (_, i) => ({ ordinal: offset + i }))
      return new Response(JSON.stringify({ items, total, limit, offset }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  return calls
}

afterEach(() => vi.unstubAllGlobals())

describe('list endpoints return complete lists', () => {
  it('pages the transcript until total', async () => {
    const calls = pager(1500)
    const page = await api.getTranscript('m1')
    expect(page.items).toHaveLength(1500)
    expect(page.total).toBe(1500)
    expect(page.items.at(-1)).toEqual({ ordinal: 1499 })
    expect(calls.map((u) => u.searchParams.get('offset') ?? '0')).toEqual(['0', '1000'])
  })

  it('pages messages so the newest are never cut off', async () => {
    pager(450)
    const page = await api.listMessages('s1')
    expect(page.items).toHaveLength(450)
    expect(page.items.at(-1)).toEqual({ ordinal: 449 })
  })
})
