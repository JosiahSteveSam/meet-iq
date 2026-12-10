// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api, ApiError } from '../../api/client'
import { RecordPage } from './RecordPage'

// Test fixture config: audio enabled with a 1 MB limit.
vi.mock('../../api/queries', () => ({
  keys: { allMeetings: ['meetings'] },
  useConfig: () => ({
    isPending: false,
    isError: false,
    data: { features: { audio: true }, limits: { audio_max_bytes: 1_000_000 } },
  }),
}))

/** Minimal MediaRecorder double: stopping every track stops the recorder (MediaRecorder spec). */
class FakeRecorder {
  static isTypeSupported = () => true
  mimeType = 'audio/webm'
  state = 'inactive'
  ondataavailable: ((e: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  stream: { getTracks: () => { stop: () => void }[] }
  constructor(stream: { getTracks: () => { stop: () => void }[] }) {
    this.stream = stream
    recorders.push(this)
  }
  start() {
    this.state = 'recording'
  }
  stop() {
    if (this.state === 'inactive') return
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['audio'], { type: 'audio/webm' }) })
    this.onstop?.()
  }
}
let recorders: FakeRecorder[] = []

beforeEach(() => {
  recorders = []
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  const track = { stop: () => recorders.at(-1)?.stop() }
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia: async () => ({ getTracks: () => [track] }) },
  })
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:fixture', revokeObjectURL: () => {} }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function renderPage() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <RecordPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const importFile = (file: File) =>
  fireEvent.change(document.querySelector('input[type=file]')!, { target: { files: [file] } })

it('leaving the page mid-recording does not upload the audio', async () => {
  const transcribe = vi.spyOn(api, 'transcribeAudio')
  const view = renderPage()
  await act(async () => fireEvent.click(screen.getByRole('button', { name: /start recording/i })))
  expect(recorders).toHaveLength(1)
  view.unmount()
  await new Promise((resolve) => setTimeout(resolve, 20))
  expect(transcribe).not.toHaveBeenCalled()
})

it('a failed import can be retried with the same file', async () => {
  const transcribe = vi
    .spyOn(api, 'transcribeAudio')
    .mockRejectedValueOnce(new ApiError(429, { code: 'PROVIDER_RATE_LIMITED', message: 'Rate limited', retryable: true }, null))
    .mockResolvedValueOnce({ language: 'en', duration_ms: 1000, turns: [{ speaker: 'Unknown', start_ms: 0, end_ms: 1000, text: 'hi' }] })
  renderPage()
  const file = new File(['RIFF'], 'clip.wav', { type: 'audio/wav' })
  importFile(file)
  const retry = await screen.findByRole('button', { name: /retry transcription/i })
  // The user already has an imported file; only in-browser recordings need a download.
  expect(screen.queryByRole('link', { name: /download recording/i })).toBeNull()
  fireEvent.click(retry)
  await waitFor(() => expect(transcribe).toHaveBeenCalledTimes(2))
  expect(transcribe.mock.calls[1][0]).toBe(file)
  await screen.findByRole('heading', { name: 'Review transcript' })
})

it('an oversize import is rejected before upload', async () => {
  const transcribe = vi.spyOn(api, 'transcribeAudio')
  renderPage()
  importFile(new File([new Uint8Array(1_000_001)], 'long.mp3', { type: 'audio/mpeg' }))
  await screen.findByText(/larger than the 1 MB limit/i)
  expect(transcribe).not.toHaveBeenCalled()
})

it('an unsupported file offers no retry or download', async () => {
  vi.spyOn(api, 'transcribeAudio').mockRejectedValueOnce(
    new ApiError(415, { code: 'UNSUPPORTED_MEDIA', message: 'Use a WebM, MP4/M4A, WAV or MP3 audio file.', retryable: false }, null),
  )
  renderPage()
  importFile(new File(['not audio'], 'fake.webm', { type: 'audio/webm' }))
  await screen.findByText(/Use a WebM/)
  expect(screen.queryByRole('button', { name: /retry transcription/i })).toBeNull()
  expect(screen.queryByRole('link', { name: /download recording/i })).toBeNull()
})

it('a failed recording can be downloaded so the audio is not lost', async () => {
  vi.spyOn(api, 'transcribeAudio').mockRejectedValueOnce(
    new ApiError(429, { code: 'PROVIDER_RATE_LIMITED', message: 'Rate limited', retryable: true }, null),
  )
  renderPage()
  await act(async () => fireEvent.click(screen.getByRole('button', { name: /start recording/i })))
  await act(async () => fireEvent.click(screen.getByRole('button', { name: /stop/i })))
  expect(await screen.findByRole('link', { name: /download recording/i })).toBeTruthy()
  expect(screen.getByRole('button', { name: /retry transcription/i })).toBeTruthy()
})

it('recording needs no checkbox: pressing Start or Import is the consent, stated beside them', () => {
  renderPage()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect((screen.getByRole('button', { name: /start recording/i }) as HTMLButtonElement).disabled).toBe(false)
  expect((document.querySelector('input[type=file]') as HTMLInputElement).disabled).toBe(false)
  expect(screen.getByText(/permission from everyone being recorded/i)).toBeTruthy()
})
