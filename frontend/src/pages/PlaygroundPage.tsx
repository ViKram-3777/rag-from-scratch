import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { AnswerPanel } from '../components/playground/AnswerPanel'
import { AskForm } from '../components/playground/AskForm'
import { EvidencePanel } from '../components/playground/EvidencePanel'
import { HistoryList } from '../components/playground/HistoryList'
import { PipelineTrace } from '../components/playground/PipelineTrace'
import { Badge, ErrorBanner, Spinner } from '../components/ui'
import { useAsk, useKb, useQueryDetail } from '../hooks/queries'
import { fromAskResponse, fromQueryDetail, type AnswerView } from '../lib/answer'
import { loadAskOptions, saveAskOptions, toAskRequest, type AskOptions } from '../lib/askOptions'
import { ApiError } from '../services/api'

function Elapsed() {
  const [s, setS] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setS((x) => x + 1), 1000)
    return () => clearInterval(t)
  }, [])
  return <span className="tabular-nums">{s}s</span>
}

export default function PlaygroundPage() {
  const kbId = Number(useParams().kbId)
  const [params, setParams] = useSearchParams()
  const kbQ = useKb(kbId)
  const ask = useAsk(kbId)
  const [options, setOptions] = useState<AskOptions>(loadAskOptions)
  const [live, setLive] = useState<AnswerView | null>(null)
  const [activeMarker, setActiveMarker] = useState<number | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const historyParam = params.get('q')
  const historyId = historyParam && /^\d+$/.test(historyParam) ? Number(historyParam) : null
  const detailQ = useQueryDetail(live ? null : historyId)
  const view: AnswerView | null = live ?? (detailQ.data ? fromQueryDetail(detailQ.data) : null)

  useEffect(() => () => abortRef.current?.abort(), [])

  const updateOptions = (o: AskOptions) => { setOptions(o); saveAskOptions(o) }

  const submit = (query: string) => {
    abortRef.current?.abort()
    const ctrl = new AbortController()
    abortRef.current = ctrl
    setActiveMarker(null)
    ask.mutate({ body: toAskRequest(query, options), signal: ctrl.signal }, {
      onSuccess: (r) => {
        setLive(fromAskResponse(r))
        setParams(r.query_id ? { q: String(r.query_id) } : {}, { replace: true })
      },
    })
  }

  const cancel = () => { abortRef.current?.abort(); ask.reset() }

  const selectHistory = (id: number) => {
    setLive(null)
    setActiveMarker(null)
    setParams({ q: String(id) })
  }

  const onCite = (m: number) => setActiveMarker((cur) => (cur === m ? null : m))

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
  const askError = ask.isError && !(ask.error instanceof DOMException && ask.error.name === 'AbortError') ? ask.error : null

  return (
    <div className="space-y-6">
      <div>
        <Link to={`/knowledge-bases/${kbId}`} className="text-sm text-indigo-600 hover:underline dark:text-indigo-400">← {kb.name}</Link>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight">Playground</h1>
          <Badge tone="indigo">{kb.embedding_model}</Badge>
        </div>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Ask questions about this knowledge base and see every pipeline stage that produced the answer.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="@container min-w-0 space-y-4">
          <AskForm options={options} onOptionsChange={updateOptions} onSubmit={submit} busy={ask.isPending} onCancel={cancel} />

          {ask.isPending && (
            <div role="status" className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
              <Spinner decorative /> Retrieving and generating… <Elapsed />
              <span className="text-xs text-slate-500">Local models can take 10–60 s, more for Self-RAG and CRAG.</span>
            </div>
          )}
          {askError && <ErrorBanner message={askError.message} />}
          {!live && historyId != null && detailQ.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
          {!live && detailQ.isError && <ErrorBanner message={detailQ.error.message} onRetry={() => detailQ.refetch()} />}

          {view && !ask.isPending && (
            <>
              <AnswerPanel view={view} activeMarker={activeMarker} onCite={onCite}
                pipelineHref={view.queryId ? `/knowledge-bases/${kbId}/pipeline?q=${view.queryId}` : undefined} />
              <div className="grid gap-4 @4xl:grid-cols-2">
                <EvidencePanel view={view} activeMarker={activeMarker} />
                <PipelineTrace rows={view.pipeline} totalMs={view.latencyMs} />
              </div>
            </>
          )}
        </div>
        <aside className="min-w-0">
          <HistoryList kbId={kbId} selectedId={view?.queryId ?? historyId} onSelect={selectHistory} />
        </aside>
      </div>
    </div>
  )
}
