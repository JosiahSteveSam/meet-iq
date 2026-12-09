export type AnswerSegment = { kind: 'text'; value: string } | { kind: 'cite'; number: number }

// ASCII digits only, matching the server's citation validator.
const MARKER = /\[([0-9]+)\]/g

/** Split an answer into text runs and `[n]` citation markers, preserving order. */
export function splitAnswer(text: string): AnswerSegment[] {
  const segments: AnswerSegment[] = []
  let last = 0
  for (const match of text.matchAll(MARKER)) {
    const index = match.index ?? 0
    if (index > last) segments.push({ kind: 'text', value: text.slice(last, index) })
    segments.push({ kind: 'cite', number: Number(match[1]) })
    last = index + match[0].length
  }
  if (last < text.length) segments.push({ kind: 'text', value: text.slice(last) })
  return segments
}
