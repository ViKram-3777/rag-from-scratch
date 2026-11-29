import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ChunkViewer } from '../components/ChunkViewer'
import { DocumentTable } from '../components/DocumentTable'
import { IndexStatsCard } from '../components/IndexStatsCard'
import { ReindexDialog } from '../components/ReindexDialog'
import { UploadPanel } from '../components/UploadPanel'
import { Badge, ConfirmDialog, ErrorBanner, Spinner } from '../components/ui'
import {
  isActiveJob, isBusyDoc, qk, useDeleteDocument, useDocuments, useEmbeddingJobs, useIndexStats, useKb, useRetryJob,
} from '../hooks/queries'
import { useGrace } from '../hooks/useGrace'
import { ApiError } from '../services/api'
import type { DocumentItem } from '../types/api'

export default function KnowledgeBasePage() {
  const kbId = Number(useParams().kbId)
  const qc = useQueryClient()
  const kbQ = useKb(kbId)
  const docsQ = useDocuments(kbId)
  const docs = docsQ.data ?? []
  const docsActive = useGrace(docs.some(isBusyDoc), 8000) // embedding jobs start just after ingestion finishes
  const jobsQ = useEmbeddingJobs(kbId, (jobs) => docsActive || (jobs ?? []).some(isActiveJob))
  const jobs = jobsQ.data ?? []
  const busy = docsActive || jobs.some(isActiveJob)
  const statsQ = useIndexStats(kbId, busy)
  const deleteDoc = useDeleteDocument(kbId)
  const retry = useRetryJob(kbId)

  const [viewDoc, setViewDoc] = useState<DocumentItem | null>(null)
  const [reindexDoc, setReindexDoc] = useState<DocumentItem | null>(null)
  const [deletingDoc, setDeletingDoc] = useState<DocumentItem | null>(null)

  const wasBusy = useRef(busy)
  useEffect(() => {
    if (wasBusy.current && !busy) void qc.invalidateQueries({ queryKey: qk.stats(kbId) }) // final numbers
    wasBusy.current = busy
  }, [busy, kbId, qc])

  if (!Number.isFinite(kbId) || (kbQ.error instanceof ApiError && kbQ.error.status === 404)) {
    return (
      <div className="space-y-3">
        <ErrorBanner message="Knowledge base not found." />
        <Link to="/knowledge-bases" className="text-sm text-indigo-600 hover:underline dark:text-indigo-400">← Back to knowledge bases</Link>
      </div>
    )
  }
  if (kbQ.isLoading) return <div className="flex justify-center py-12"><Spinner size={28} /></div>
  if (kbQ.isError) return <ErrorBanner message={kbQ.error.message} onRetry={() => kbQ.refetch()} />
  const kb = kbQ.data!

  return (
    <div className="space-y-6">
      <div>
        <Link to="/knowledge-bases" className="text-sm text-indigo-600 hover:underline dark:text-indigo-400">← Knowledge bases</Link>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight">{kb.name}</h1>
          <Badge tone="indigo">{kb.embedding_model}</Badge>
          <Link to={`/knowledge-bases/${kbId}/evaluation`}
            className="ml-auto inline-flex items-center rounded-md border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700">
            Evaluate
          </Link>
          <Link to={`/knowledge-bases/${kbId}/pipeline`}
            className="inline-flex items-center rounded-md border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700">
            Pipeline
          </Link>
          <Link to={`/knowledge-bases/${kbId}/playground`}
            className="inline-flex items-center rounded-md bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-indigo-500">
            Ask questions →
          </Link>
        </div>
        {kb.description && <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{kb.description}</p>}
      </div>

      <UploadPanel kbId={kbId} />

      <section aria-labelledby="docs-heading">
        <div className="mb-3 flex items-center gap-2">
          <h2 id="docs-heading" className="text-base font-semibold">Documents</h2>
          {busy && <span className="inline-flex items-center gap-1 text-xs text-slate-500"><Spinner size={12} decorative /> Updating</span>}
        </div>
        {docsQ.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
        {docsQ.isError && <ErrorBanner message={docsQ.error.message} onRetry={() => docsQ.refetch()} />}
        {jobsQ.isError && <div className="mb-3"><ErrorBanner message={`Could not load embedding status: ${jobsQ.error.message}`} onRetry={() => jobsQ.refetch()} /></div>}
        {docsQ.data && (
          <DocumentTable docs={docs} jobs={jobs} model={kb.embedding_model}
            retryingJobId={retry.isPending ? retry.variables : null}
            onView={setViewDoc} onReindex={setReindexDoc} onDelete={setDeletingDoc}
            onRetryJob={(j) => retry.mutate(j.id)} />
        )}
        {retry.isError && <div className="mt-3"><ErrorBanner message={retry.error.message} /></div>}
      </section>

      {statsQ.data && <IndexStatsCard stats={statsQ.data} />}

      {viewDoc && <ChunkViewer doc={viewDoc} onClose={() => setViewDoc(null)} />}
      {reindexDoc && <ReindexDialog doc={reindexDoc} kbId={kbId} onClose={() => setReindexDoc(null)} />}
      {deletingDoc && (
        <ConfirmDialog title="Delete document?" confirmLabel="Delete" busy={deleteDoc.isPending}
          error={deleteDoc.isError ? deleteDoc.error.message : null}
          message={`“${deletingDoc.filename}” and its chunks and vectors will be permanently deleted.`}
          onCancel={() => { setDeletingDoc(null); deleteDoc.reset() }}
          onConfirm={() => deleteDoc.mutate(deletingDoc.id, { onSuccess: () => setDeletingDoc(null) })} />
      )}
    </div>
  )
}