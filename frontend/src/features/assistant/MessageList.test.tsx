// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import type { Citation, Message } from '../../api/client'
import { MessageList } from './MessageList'

afterEach(cleanup)

const citation = (number: number): Citation =>
  ({
    number,
    meeting_id: 'm1',
    meeting_title: 'Kickoff',
    meeting_date: '2026-11-16',
    turn_id: `t${number}`,
    speaker: 'Sarah',
    start_ms: number * 1000,
    excerpt: 'text',
  }) as Citation

// Test fixture: a stored assistant message, not application output.
const answer = {
  id: 'a1',
  session_id: 's1',
  ordinal: 1,
  role: 'assistant',
  content: 'First [1] and second [2].',
  status: 'ready',
  client_message_id: null,
  reply_to_id: 'u1',
  answer_status: 'answered',
  model_id: 'fixture',
  error_code: null,
  citations: [citation(1), citation(2)],
  diagnostics: null,
  created_at: '',
  updated_at: '',
} as Message

it('clicking a citation chip selects that citation', () => {
  const onSelect = vi.fn()
  render(
    <MemoryRouter>
      <MessageList
        messages={[answer]}
        pending={null}
        selectedId="a1"
        activeNumber={null}
        onSelect={onSelect}
        onRetry={() => {}}
        showDiagnostics={false}
      />
    </MemoryRouter>,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Show source 2' }))
  expect(onSelect).toHaveBeenLastCalledWith('a1', 2)
})
