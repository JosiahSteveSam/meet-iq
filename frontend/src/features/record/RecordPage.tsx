import { useMutation } from '@tanstack/react-query'
import { Download, Loader2, Mic, RotateCw, ShieldCheck, Square, Trash2, Upload } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError, type TranscriptDraft } from '../../api/client'
import { useConfig } from '../../api/queries'
import { EmptyState, ErrorState, Loading } from '../../components/States'
import { formatMs } from '../../lib/format'
import { ReviewDraft } from './ReviewDraft'

type Source = { blob: Blob; filename: string; kind: 'recorded' | 'audio_upload' }

// Speech-quality Opus keeps a 24 MB upload under ~1.5 hours instead of ~25 minutes.
const AUDIO_BITS_PER_SECOND = 32_000

function pickMimeType(): string {
  for (const type of ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4']) {
    if (MediaRecorder.isTypeSupported(type)) return type
  }
  return ''
}

function extensionFor(mime: string): string {
  return mime.includes('mp4') ? 'mp4' : 'webm'
}

export function RecordPage() {
  const config = useConfig()
  const [title, setTitle] = useState('')
  const [consent, setConsent] = useState(false)
  const [recording, setRecording] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [micError, setMicError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [source, setSource] = useState<Source | null>(null)
  const [draft, setDraft] = useState<{ draft: TranscriptDraft; kind: Source['kind'] } | null>(null)
  const recorder = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])
  const discardNext = useRef(false)
  const recordedBytes = useRef(0)
  const limit = config.data?.limits.audio_max_bytes ?? 0

  const transcribe = useMutation({
    mutationFn: (source: Source) => api.transcribeAudio(source.blob, source.filename),
    onSuccess: (result, sent) => setDraft({ draft: result, kind: sent.kind }),
  })

  // Keep the audio until a draft exists so a failed transcription can be retried or downloaded.
  const send = (next: Source) => {
    setNotice(null)
    transcribe.reset()
    if (next.blob.size > limit) {
      setSource(null)
      setNotice(`${next.filename} is larger than the ${Math.floor(limit / 1_000_000)} MB limit.`)
      return
    }
    setSource(next)
    transcribe.mutate(next)
  }
  // Network failures (no ApiError) and provider errors marked retryable can succeed on a retry.
  const canRetry =
    transcribe.isError && (!(transcribe.error instanceof ApiError) || transcribe.error.retryable)
  const downloadUrl = useMemo(() => (source ? URL.createObjectURL(source.blob) : null), [source])
  useEffect(() => () => {
    if (downloadUrl) URL.revokeObjectURL(downloadUrl)
  }, [downloadUrl])

  useEffect(() => {
    if (!recording) return
    const started = Date.now() - elapsed
    const timer = window.setInterval(() => setElapsed(Date.now() - started), 250)
    return () => window.clearInterval(timer)
    // elapsed is only the starting offset; re-running on every tick would reset the timer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recording])

  // Release the microphone if the page unmounts mid-recording.
  useEffect(
    () => () => {
      // Stopping the tracks ends the recorder; abandoned audio must not be uploaded.
      discardNext.current = true
      recorder.current?.stream.getTracks().forEach((t) => t.stop())
    },
    [],
  )

  const start = async () => {
    setMicError(null)
    setNotice(null)
    setSource(null)
    transcribe.reset()
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mimeType = pickMimeType()
      const rec = new MediaRecorder(stream, {
        audioBitsPerSecond: AUDIO_BITS_PER_SECOND,
        ...(mimeType ? { mimeType } : {}),
      })
      chunks.current = []
      recordedBytes.current = 0
      discardNext.current = false
      rec.ondataavailable = (event) => {
        if (event.data.size === 0) return
        chunks.current.push(event.data)
        recordedBytes.current += event.data.size
        if (recordedBytes.current > limit * 0.95 && rec.state === 'recording') {
          rec.stop()
          setNotice('Recording stopped automatically at the upload size limit.')
        }
      }
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        setRecording(false)
        if (discardNext.current) {
          chunks.current = []
          return
        }
        const type = rec.mimeType || mimeType || 'audio/webm'
        const blob = new Blob(chunks.current, { type })
        send({ blob, filename: `recording.${extensionFor(type)}`, kind: 'recorded' })
      }
      recorder.current = rec
      rec.start(1000)
      setElapsed(0)
      setRecording(true)
    } catch {
      setMicError('Microphone access was blocked or is unavailable. Check the browser permission and try again.')
    }
  }

  const stop = (discard: boolean) => {
    discardNext.current = discard
    recorder.current?.stop()
    if (discard) setElapsed(0)
  }

  if (config.isPending) return <Loading />
  if (config.isError) return <ErrorState error={config.error} title="Configuration could not be loaded" />
  if (!config.data.features.audio) {
    return (
      <EmptyState icon={<Mic className="size-5" aria-hidden />} title="Recording is not enabled">
        Audio transcription is turned off or has no provider configured on the server.
      </EmptyState>
    )
  }
  if (draft) {
    return (
      <ReviewDraft
        draft={draft.draft}
        initialTitle={title.trim() || 'Recorded meeting'}
        sourceType={draft.kind}
        onDiscard={() => {
          setDraft(null)
          setElapsed(0)
        }}
      />
    )
  }

  const maxMb = Math.floor(config.data.limits.audio_max_bytes / 1_000_000)
  const busy = transcribe.isPending
  return (
    <div className="mx-auto max-w-[800px] px-9 py-9">
      <div className="flex items-start justify-between gap-6">
        <div>
          <p className="eyebrow">Capture</p>
          <h1 className="mt-2 text-[30px] font-bold tracking-tight">Record meeting</h1>
          <p className="mt-1.5 text-muted">Record microphone audio, then review the transcript before saving.</p>
        </div>
        <label className={`btn-secondary ${!consent || recording || busy ? 'pointer-events-none opacity-50' : 'cursor-pointer'}`}>
          <Upload className="size-4" aria-hidden />
          Import audio
          <input
            type="file"
            accept=".webm,.mp4,.m4a,.wav,.mp3,audio/*"
            className="sr-only"
            disabled={!consent || recording || busy}
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) send({ blob: file, filename: file.name, kind: 'audio_upload' })
            }}
          />
        </label>
      </div>

      <div className="card mt-6 flex items-center justify-between gap-6 px-5 py-4">
        <div>
          <p className="font-semibold">Meeting title</p>
          <p className="text-xs text-muted">You can edit this before saving.</p>
        </div>
        <input className="input max-w-xs" value={title} maxLength={200} placeholder="Engineering sync" onChange={(e) => setTitle(e.target.value)} />
      </div>

      <section className="card mt-4 flex flex-col items-center px-6 py-8 text-center" aria-live="polite">
        <span
          className={`grid size-14 place-items-center rounded-full ${recording ? 'animate-pulse bg-danger-soft text-danger' : 'bg-canvas text-muted'}`}
        >
          {busy ? <Loader2 className="size-6 animate-spin" aria-hidden /> : <Mic className="size-6" aria-hidden />}
        </span>
        <p className="mt-3 font-semibold">
          {busy ? 'Transcribing…' : recording ? 'Recording in progress' : 'Ready to record'}
        </p>
        <p className="mt-2 font-mono text-[44px] font-semibold tracking-tight" aria-label="Elapsed time">
          {formatMs(elapsed)}
        </p>
        <div className="mt-5 flex gap-2.5">
          {recording ? (
            <>
              <button type="button" className="btn-danger" onClick={() => stop(false)}>
                <Square className="size-4" aria-hidden />
                Stop &amp; transcribe
              </button>
              <button type="button" className="btn-secondary" onClick={() => stop(true)}>
                <Trash2 className="size-4" aria-hidden />
                Discard
              </button>
            </>
          ) : (
            <button type="button" className="btn-primary" disabled={!consent || busy} onClick={() => void start()}>
              <Mic className="size-4" aria-hidden />
              Start recording
            </button>
          )}
        </div>
        <p className="mt-3 text-xs text-muted">
          Transcription begins after recording stops. Audio files up to {maxMb} MB: WebM, MP4/M4A, WAV or MP3.
        </p>
        {micError && <p role="alert" className="mt-3 text-[13px] text-danger">{micError}</p>}
        {notice && <p role="status" className="mt-3 text-[13px] text-warn">{notice}</p>}
        {transcribe.isError && (
          <div className="mt-4 w-full text-left">
            <ErrorState error={transcribe.error} title="Transcription failed" />
            {source && (canRetry || source.kind === 'recorded') && (
              <div className="mt-3 flex justify-center gap-2">
                {canRetry && (
                  <button type="button" className="btn-primary" onClick={() => send(source)}>
                    <RotateCw className="size-4" aria-hidden />
                    Retry transcription
                  </button>
                )}
                {/* An imported file is already on the user's disk; only a recording can be lost. */}
                {source.kind === 'recorded' && downloadUrl && (
                  <a className="btn-secondary" href={downloadUrl} download={source.filename}>
                    <Download className="size-4" aria-hidden />
                    Download recording
                  </a>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      <section className="mt-4 flex gap-3 rounded-xl border border-line bg-accent-soft/50 px-5 py-4">
        <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
        <div>
          <p className="font-semibold">Recording consent</p>
          <label className="mt-1 flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={consent} disabled={recording} onChange={(e) => setConsent(e.target.checked)} />
            <span>I have permission from the participants to record and process this conversation.</span>
          </label>
          <p className="mt-1 text-[13px] text-muted">
            Audio is sent to the configured transcription provider and deleted from this workspace right after
            transcription. Nothing is saved until you review and save the draft.
          </p>
        </div>
      </section>
    </div>
  )
}
