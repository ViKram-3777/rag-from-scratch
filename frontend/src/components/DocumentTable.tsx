import { useState } from 'react'
import { formatBytes, formatDate } from '../lib/format'
import { latestJob } from '../lib/jobs'
import type { DocStatus, DocumentItem, EmbeddingJob } from '../types/api'
import { Badge, Button, EmptyState, inputClass, Spinner } from './ui'

const STATUS: Record<DocStatus, { label: string; tone: 'gray' | 'blue' | 'green' | 'red' }> = {
  pending: { label: 'Pending', tone: 'gray' },
  processing: { label: 'Processing', tone: 'blue' },
  ready: { label: 'Ready', tone: 'green' },
  failed: { label: 'Failed', tone: 'red' },
}

export function DocStatusBadge({ status }: { status: DocStatus }) {
  const s = STATUS[status]
  return (
    <Badge tone={s.tone}>
      {status === 'processing' && <Spinner size={10} decorative />}
      {s.label}
    </Badge>
  )
}

function EmbeddingCell({ doc, job, retrying, onRetry }: {
  doc: DocumentItem; job: EmbeddingJob | undefined; retrying: boolean; onRetry: (j: EmbeddingJob) => void
}) {
  if (doc.status !== 'ready') return <span className="text-slate-400">—</span>
  if (!job) return <span className="text-xs text-slate-500">Waiting…</span>
  if (job.status === 'queued') return <span className="text-xs text-slate-500">Queued</span>
  if (job.status === 'running') {
    const pct = job.chunks_total ? Math.round((job.chunks_done / job.chunks_total) * 100) : 0
    return (
      <div className="w-28">
        <div role="progressbar" aria-label="Embedding progress" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}
          className="h-1.5 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700">
          <div className="h-full bg-indigo-500 transition-all" style={{ width: `${pct}%` }} />
        </div>
        <span className="text-xs text-slate-500">{job.chunks_done}/{job.chunks_total}</span>
      </div>
    )
  }
  if (job.status === 'done') return <span className="text-xs text-green-700 dark:text-green-400">{job.chunks_total} vectors</span>
  return (
    <span className="inline-flex items-center gap-2">
      <span className="text-xs text-red-600 dark:text-red-400" title={job.error ?? undefined}>Embedding failed</span>
      <Button size="sm" variant="secondary" loading={retrying} onClick={() => onRetry(job)}>Retry</Button>
    </span>
  )
}

export function DocumentTable({ docs, jobs, model, retryingJobId = null, onView, onReindex, onDelete, onRetryJob }: {
  docs: DocumentItem[]; jobs: EmbeddingJob[]; model: string; retryingJobId?: number | null
  onView: (d: DocumentItem) => void; onReindex: (d: DocumentItem) => void
  onDelete: (d: DocumentItem) => void; onRetryJob: (j: EmbeddingJob) => void
}) {
  const [query, setQuery] = useState('')
  if (docs.length === 0) {
    return <EmptyState title="No documents yet" description="Upload files above to start building this knowledge base." />
  }
  const q = query.trim().toLowerCase()
  const shown = q
    ? docs.filter((d) => d.filename.toLowerCase().includes(q) || d.file_type.includes(q) || (d.doc_class ?? '').includes(q))
    : docs

  return (
    <div>
      <input aria-label="Search documents" placeholder="Search by name, type or class…" className={`${inputClass} mb-3 max-w-xs`}
        value={query} onChange={(e) => setQuery(e.target.value)} />
      {shown.length === 0 ? (
        <p className="py-6 text-center text-sm text-slate-500">No documents match “{query}”.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
          <table className="w-full min-w-[56rem] text-left text-sm">
            <thead className="bg-slate-100 text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-900 dark:text-slate-400">
              <tr>
                {['Name', 'Type', 'Size', 'Status', 'Chunks', 'Embeddings', 'Uploaded', ''].map((h) => (
                  <th key={h} scope="col" className="px-3 py-2 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white dark:divide-slate-800 dark:bg-slate-950">
              {shown.map((d) => {
                const job = latestJob(d.id, jobs, model)
                const busy = d.status === 'pending' || d.status === 'processing'
                return (
                  <tr key={d.id}>
                    <td className="max-w-xs px-3 py-2">
                      <div className="truncate font-medium" title={d.filename}>{d.filename}</div>
                      {d.doc_class && <div className="text-xs text-slate-500">{d.doc_class}</div>}
                    </td>
                    <td className="px-3 py-2 uppercase text-slate-500">{d.file_type}</td>
                    <td className="px-3 py-2 text-slate-500">{formatBytes(d.size_bytes)}</td>
                    <td className="px-3 py-2">
                      <DocStatusBadge status={d.status} />
                      {d.status === 'failed' && d.error && <div className="mt-1 max-w-[14rem] text-xs text-red-600 dark:text-red-400">{d.error}</div>}
                    </td>
                    <td className="px-3 py-2 text-slate-500">{d.stats?.chunk_count ?? '—'}</td>
                    <td className="px-3 py-2">
                      <EmbeddingCell doc={d} job={job} retrying={job?.id === retryingJobId} onRetry={onRetryJob} />
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-500">{formatDate(d.created_at)}</td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      <div className="inline-flex gap-1">
                        <Button size="sm" variant="ghost" disabled={d.status !== 'ready'} onClick={() => onView(d)}>Chunks</Button>
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => onReindex(d)}>Re-index</Button>
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDelete(d)}>Delete</Button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}