import { useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { NodeDetails } from '../components/pipeline/NodeDetails'
import { PipelineDiagram, SOURCE_BADGE } from '../components/pipeline/PipelineDiagram'
import { HistoryList } from '../components/playground/HistoryList'
import { Badge, Button, ErrorBanner, Spinner } from '../components/ui'
import { useKb, useQueryDetail, useRerankModels } from '../hooks/queries'
import { formatMs, fromQueryDetail, MODE_LABELS, statusInfo } from '../lib/answer'
import { analyzeRun, type NodeId } from '../lib/pipeline'
import { ApiError } from '../services/api'

const linkClass = 'text-sm text-indigo-600 hover:underline dark:text-indigo-400'

function Legend({ hasRun }: { hasRun: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-slate-500">
      <span className="flex items-center gap-1.5">
        {(['local', 'model', 'llm', 'mixed'] as const).map((k) => <Badge key={k} tone={SOURCE_BADGE[k].tone}>{SOURCE_BADGE[k].label}</Badge>)}
      </span>
      {hasRun && (
        <span className="flex items-center gap-3">
          <span className="flex items-center gap-1"><span className="h-3 w-3 rounded border border-indigo-400 bg-indigo-50 dark:bg-indigo-950" /> ran</span>
          <span className="flex items-center gap-1"><span className="h-3 w-3 rounded border border-dashed border-slate-400" /> skipped</span>
          <span className="flex items-center gap-1"><span className="h-3 w-3 rounded border border-red-400 bg-red-50 dark:bg-red-950" /> error</span>
        </span>
      )}
    </div>
  )
}

export default function PipelinePage() {
  const kbId = Number(useParams().kbId)
  const [params, setParams] = useSearchParams()
  const kbQ = useKb(kbId)
  const qParam = params.get('q')
  const queryId = qParam && /^\d+$/.test(qParam) ? Number(qParam) : null
  const detailQ = useQueryDetail(queryId)
  const view = useMemo(() => (detailQ.data ? fromQueryDetail(detailQ.data) : null), [detailQ.data])
  const rerankersQ = useRerankModels()
  const localRerankers = useMemo(
    () => (rerankersQ.data ?? []).filter((r) => r.provider === 'local').map((r) => r.name), [rerankersQ.data],
  )
  const runs = useMemo(
    () => analyzeRun(
      view ? { spans: view.pipeline.map((r) => r.span), status: view.status, abstainReason: view.abstainReason } : null,
      { localRerankers },
    ),
    [view, localRerankers],
  )
  const [selected, setSelected] = useState<NodeId | null>(null)
  const detailsRef = useRef<HTMLDivElement>(null)
  const select = (id: NodeId) => {
    setSelected(id)
    // on narrow screens the details panel sits below the diagram, so bring it into view
    if (window.matchMedia?.('(max-width: 1023px)').matches) {
      requestAnimationFrame(() => detailsRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }))
    }
  }
  const [hideSkipped, setHideSkipped] = useState(false)
  const hasRun = view !== null
  const partialTrace = hasRun && runs.embedding.state === 'skipped' && runs.dense.state === 'skipped' && runs.sparse.state === 'skipped'
    && view.pipeline.some((r) => r.span.stage === 'retrieval')

  if (!Number.isFinite(kbId) || (kbQ.error instanceof ApiError && kbQ.error.status === 404)) {
    return (
      <div className="space-y-3">
        <ErrorBanner message="Knowledge base not found." />
        <Link to="/knowledge-bases" className={linkClass}>← Back to knowledge bases</Link>
      </div>
    )
  }
  if (kbQ.isLoading) return <div className="flex justify-center py-12"><Spinner size={28} /></div>
  if (kbQ.isError) return <ErrorBanner message={kbQ.error.message} onRetry={() => kbQ.refetch()} />
  const kb = kbQ.data!
  const status = view ? statusInfo(view.status) : null

  return (
    <div className="space-y-6">
      <div>
        <Link to={`/knowledge-bases/${kbId}`} className={linkClass}>← {kb.name}</Link>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight">Pipeline Visualizer</h1>
          <Badge tone="indigo">{kb.embedding_model}</Badge>
          <Link to={`/knowledge-bases/${kbId}/playground${queryId ? `?q=${queryId}` : ''}`}
            className="ml-auto inline-flex items-center rounded-md border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700">
            Open in Playground →
          </Link>
        </div>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          {hasRun ? 'How this question went through the pipeline. Select a stage for its trace data.'
            : 'Every stage of the RAG pipeline. Pick a question from the history to see which stages ran, and how long each took.'}
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-4">
          {queryId !== null && detailQ.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
          {detailQ.isError && <ErrorBanner message={detailQ.error.message} onRetry={() => detailQ.refetch()} />}

          {view && status && (
            <section aria-label="Selected question" className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex flex-wrap items-center gap-2">
                <p className="min-w-0 flex-1 font-medium">“{view.question}”</p>
                <Badge tone={status.tone}>{status.label}</Badge>
                <Badge tone="indigo">{MODE_LABELS[view.mode] ?? view.mode}</Badge>
                <span className="text-xs tabular-nums text-slate-500">{formatMs(view.latencyMs)} · {view.llmCalls} LLM call{view.llmCalls === 1 ? '' : 's'}</span>
              </div>
              {partialTrace && (
                <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">
                  This question was saved before retrieval details were kept, so the retrieval sub-stages show as skipped. Ask it again to see them.
                </p>
              )}
            </section>
          )}

          <section aria-labelledby="diagram-heading" className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <h2 id="diagram-heading" className="text-base font-semibold">{hasRun ? 'This run' : 'Architecture'}</h2>
              <div className="flex items-center gap-2">
                {hasRun && (
                  <Button size="sm" variant="secondary" onClick={() => setHideSkipped((v) => !v)} aria-pressed={hideSkipped}>
                    {hideSkipped ? 'Show all stages' : 'Hide skipped stages'}
                  </Button>
                )}
                {hasRun && (
                  <Button size="sm" variant="ghost" onClick={() => { setParams({}); setSelected(null) }}>Show architecture</Button>
                )}
              </div>
            </div>
            <div className="mb-4"><Legend hasRun={hasRun} /></div>
            <PipelineDiagram runs={runs} totalMs={view?.latencyMs ?? 0} selected={selected} onSelect={select} hideSkipped={hideSkipped} />
          </section>
        </div>

        <aside className="min-w-0 space-y-4 lg:sticky lg:top-4 lg:self-start">
          <div ref={detailsRef} className="scroll-mt-4"><NodeDetails id={selected} run={selected ? runs[selected] : null} hasRun={hasRun} /></div>
          <HistoryList kbId={kbId} selectedId={queryId} onSelect={(id) => { setParams({ q: String(id) }); setSelected(null) }} />
        </aside>
      </div>
    </div>
  )
}
