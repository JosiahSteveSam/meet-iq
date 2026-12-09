import type { Message } from '../../api/client'

type Diagnostics = NonNullable<Message['diagnostics']>

/** Debug-only retrieval details; rendered only when the server enables the inspector. */
export function DiagnosticsPanel({ diagnostics }: { diagnostics: Diagnostics }) {
  return (
    <details className="mt-2 rounded-lg border border-line px-3 py-2 text-xs text-muted">
      <summary className="cursor-pointer font-medium">Retrieval details</summary>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt>Mode</dt>
        <dd>{diagnostics.retrieval_mode}</dd>
        <dt>Candidates</dt>
        <dd>
          {Object.entries(diagnostics.candidate_counts)
            .map(([k, v]) => `${k} ${v}`)
            .join(' · ')}
        </dd>
        <dt>Timings</dt>
        <dd>
          {Object.entries(diagnostics.stage_ms)
            .map(([k, v]) => `${k} ${Math.round(v)} ms`)
            .join(' · ')}
        </dd>
        {diagnostics.usage && (
          <>
            <dt>Tokens</dt>
            <dd>
              {diagnostics.usage.input_tokens ?? '?'} in · {diagnostics.usage.output_tokens ?? '?'} out
            </dd>
          </>
        )}
        <dt>Request</dt>
        <dd className="font-mono">{diagnostics.request_id}</dd>
      </dl>
      <table className="mt-2 w-full font-mono">
        <thead>
          <tr className="text-left">
            <th className="font-medium">chunk</th>
            <th className="font-medium">dense</th>
            <th className="font-medium">sparse</th>
            <th className="font-medium">rrf</th>
          </tr>
        </thead>
        <tbody>
          {diagnostics.selected_chunks.map((c) => (
            <tr key={c.chunk_id}>
              <td>{c.chunk_id.slice(0, 8)}</td>
              <td>{c.dense_rank ?? '–'}</td>
              <td>{c.sparse_rank ?? '–'}</td>
              <td>{c.fused_score?.toFixed(4) ?? '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}
