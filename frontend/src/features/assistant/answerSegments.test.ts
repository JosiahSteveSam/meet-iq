import { describe, expect, it } from 'vitest'
import { splitAnswer } from './answerSegments'

describe('splitAnswer', () => {
  it('splits text and citation markers in order', () => {
    expect(splitAnswer('Moved to Dec 18 [2] after [1].')).toEqual([
      { kind: 'text', value: 'Moved to Dec 18 ' },
      { kind: 'cite', number: 2 },
      { kind: 'text', value: ' after ' },
      { kind: 'cite', number: 1 },
      { kind: 'text', value: '.' },
    ])
  })

  it('returns plain text when there are no markers', () => {
    expect(splitAnswer('Not found in the meetings.')).toEqual([
      { kind: 'text', value: 'Not found in the meetings.' },
    ])
  })

  it('handles adjacent markers and leaves non-numeric brackets as text', () => {
    expect(splitAnswer('[1][2] see [note] [x1]')).toEqual([
      { kind: 'cite', number: 1 },
      { kind: 'cite', number: 2 },
      { kind: 'text', value: ' see [note] [x1]' },
    ])
  })
})
