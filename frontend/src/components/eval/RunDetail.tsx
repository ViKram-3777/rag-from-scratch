import { useState } from 'react'
import { isActiveRun, useCancelRun, useDocuments, useRun } from '../../hooks/queries'
import { formatMs, statusInfo } from '../../lib/answer'
import { configSummary, formatCost, formatPct, GENERATION_KEYS, metricDef, metricValue, RETRIEVAL_KEYS } from '../../lib/evaluation'
import type { EvalResult } from '../../types/api'
import { Badge, Button, ErrorBanner, Spinner } from '../ui'
import { RunProgress, RunStatusBadge } from './RunsTab'

function Stat({ label, value, hint, llm }: { label: string; value: string; hint?: string; llm?: boolean }) {
  return (
    <div className="min-w-0 rounded-lg border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-900" title={hint}>
      <dt className="truncate text-xs text-slate-500">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums">{value}</dd>
      {llm && <dd className="text-[11px] text-amber-700 dark:text-amber-300">LLM-judged</dd>}
    </div>
  )
}

type Filter = 'all' | 'misses' | 'errors'

function ResultRow({ r, names, generation }: { r: EvalResult; names: Map<number, string>; generation: boolean }) {
  const [open, setOpen] = useState(false)
  const relevant = new Set(r.relevant_document_ids)
  const found = new Set(r.retrieved.map((d) => d.document_id))
  const missed = r.relevant_document_ids.filter((id) => !found.has(id))
  const m = r.retrieval_metrics
  const st = r.answer_status ? statusInfo(r.answer_status) : null
  return (
    <li className="rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        className="flex w-full flex-wrap items-start gap-x-3 gap-y-1 px-4 py-3 text-left">
        <span className="tabular-nums text-xs text-slate-400">{r.position}</span>
        <span className="min-w-0 flex-1 font-medium">{r.question}</span>
        <span className="flex flex-wrap items-center gap-1.5 text-xs">
          {r.error && <Badge tone="red">error</Badge>}
          {!r.completed && !r.error && <Badge>pending</Badge>}
          {m && <Badge tone={m.hit_rate ? 'green' : 'red'}>{m.hit_rate ? `hit · MRR ${formatPct(m.mrr, 0)}` : 'miss'}</Badge>}
          {r.completed && !m && !r.error && <Badge>unlabelled</Badge>}
          {st && <Badge tone={st.tone}>{st.label}</Badge>}
          {r.faithfulness != null && <Badge tone="amber">faith. {formatPct(r.faithfulness, 0)}</Badge>}
          <span aria-hidden className="text-slate-400">{open ? '▴' : '▾'}</span>
        </span>
      </button>
      {open && (
        <div className="space-y-3 border-t border-slate-100 px-4 py-3 text-sm dark:border-slate-800">
          {r.error && <ErrorBanner message={r.error} />}
          <div>
            <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">Retrieved documents (ranked)</h4>
            {r.retrieved.length === 0 ? <p className="text-slate-500">Nothing retrieved.</p> : (
              <ol className="flex flex-wrap gap-1.5">
                {r.retrieved.map((d) => (
                  <li key={d.document_id}>
                    <Badge tone={relevant.has(d.document_id) ? 'green' : 'gray'}>
                      {d.rank}. {d.filename}{relevant.has(d.document_id) && <span> ✓ relevant</span>}
                    </Badge>
                  </li>
                ))}
              </ol>
            )}
            {missed.length > 0 && (
              <p className="mt-1.5 text-xs text-red-700 dark:text-red-300">
                Missed: {missed.map((id) => names.get(id) ?? `document ${id} (deleted)`).join(', ')}
              </p>
            )}
            {m && (
              <p className="mt-1.5 text-xs text-slate-500">
                {RETRIEVAL_KEYS.map((k) => `${metricDef(k).label} ${formatPct(m[k as keyof typeof m], 0)}`).join(' · ')}
              </p>
            )}
          </div>
          {generation && r.answer != null && (
            <div>
              <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">Answer</h4>
              <p className="whitespace-pre-wrap">{r.answer}</p>
              {r.expected_answer && <p className="mt-1 text-xs text-slate-500">Expected: {r.expected_answer}</p>}
            </div>
          )}
          {r.judge && (
            <div>
              <h4 className="mb-1 text-xs font-semibold uppercase text-slate-500">
                Judge <span className="normal-case text-amber-700 dark:text-amber-300">(LLM-judged)</span>
              </h4>
              <p className="text-xs text-slate-600 dark:text-slate-300">
                Faithfulness {formatPct(r.faithfulness, 0)} · Relevancy {formatPct(r.answer_relevancy, 0)}
                {r.judge.relevancy_rating != null && ` (rated ${r.judge.relevancy_rating}/5${r.judge.relevancy_reason ? `: ${r.judge.relevancy_reason}` : ''})`}
              </p>
              {r.judge.claims && r.judge.claims.length > 0 && (
                <ul className="mt-1 space-y-0.5 text-xs">
                  {r.judge.claims.map((c, i) => (
                    <li key={i} className="flex gap-1.5">
                      <span aria-hidden className={c.supported ? 'text-green-600' : 'text-red-600'}>{c.supported ? '✓' : '✗'}</span>
                      <span>
                        <span className="sr-only">{c.supported ? 'Supported: ' : 'Not supported: '}</span>{c.claim}
                        {c.verbatim && <span className="ml-1 text-slate-400">(judge said no; a passage states it word for word)</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {r.judge.warnings?.map((w) => <p key={w} className="mt-1 text-xs text-amber-700 dark:text-amber-300">{w}</p>)}
            </div>
          )}
          <p className="text-xs text-slate-400">
            {formatMs(r.latency_ms)} · {r.llm_calls} LLM call{r.llm_calls === 1 ? '' : 's'} · {r.prompt_tokens + r.completion_tokens} tokens
          </p>
        </div>
      )}
    </li>
  )
}

export function RunDetail({ kbId, datasetId, runId, onBack }: { kbId: number; datasetId: number; runId: number; onBack: () => void }) {
  const runQ = useRun(runId)
  const docsQ = useDocuments(kbId)
  const cancel = useCancelRun(kbId, datasetId)
  const [filter, setFilter] = useState<Filter>('all')
  const backBtn = <button type="button" onClick={onBack} className="text-sm text-indigo-600 hover:underline dark:text-indigo-400">← All runs</button>

  if (runQ.isLoading) return <div className="flex justify-center py-8"><Spinner /></div>
  if (runQ.isError) return <div className="space-y-3">{backBtn}<ErrorBanner message={runQ.error.message} onRetry={() => runQ.refetch()} /></div>
  const run = runQ.data!
  const m = run.metrics
  const names = new Map((docsQ.data ?? []).map((d) => [d.id, d.filename]))
  const results = run.results.filter((r) =>
    filter === 'errors' ? !!r.error : filter === 'misses' ? r.retrieval_metrics?.hit_rate === 0 : true)
  const nMiss = run.results.filter((r) => r.retrieval_metrics?.hit_rate === 0).length
  const nErr = run.results.filter((r) => r.error).length

  return (
    <div className="space-y-4">
      {backBtn}
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-xl font-semibold">{run.name}</h2>
        <RunStatusBadge run={run} />
        {isActiveRun(run) && <RunProgress run={run} />}
        {isActiveRun(run) && <Button size="sm" variant="secondary" loading={cancel.isPending} onClick={() => cancel.mutate(run.id)}>Cancel run</Button>}
      </div>
      <p className="text-sm text-slate-500">{configSummary(run.config, run.include_generation)}</p>
      {run.error && <ErrorBanner message={run.error} />}
      {run.status === 'cancelled' && m && <p className="text-sm text-amber-700 dark:text-amber-300">Cancelled: metrics cover the {m.questions} question(s) finished before cancelling.</p>}

      {m && (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          {RETRIEVAL_KEYS.map((k) => <Stat key={k} label={metricDef(k).label} value={formatPct(metricValue(m, k))} hint={metricDef(k).description} />)}
          {run.include_generation && GENERATION_KEYS.map((k) => (
            <Stat key={k} label={metricDef(k).label} value={formatPct(metricValue(m, k))} hint={metricDef(k).description} llm={metricDef(k).kind === 'llm'} />
          ))}
          <Stat label="Mean latency" value={m.mean_latency_ms == null ? '–' : formatMs(m.mean_latency_ms)} />
          <Stat label="LLM calls" value={String(m.llm_calls)} hint={`${m.prompt_tokens} prompt + ${m.completion_tokens} completion tokens`} />
          <Stat label="Estimated cost" value={formatCost(m.estimated_cost_usd)} hint="From the configured per-token prices. A local model costs $0." />
        </dl>
      )}
      {m && m.labelled < m.questions && (
        <p className="text-xs text-slate-500">Retrieval metrics are averaged over the {m.labelled} of {m.questions} questions that have relevant documents labelled.</p>
      )}

      <div className="flex flex-wrap items-center gap-2" role="radiogroup" aria-label="Filter questions">
        {([['all', `All (${run.results.length})`], ['misses', `Misses (${nMiss})`], ['errors', `Errors (${nErr})`]] as const).map(([v, label]) => (
          <button key={v} type="button" role="radio" aria-checked={filter === v} onClick={() => setFilter(v)}
            className={`rounded-full border px-3 py-1 text-sm ${filter === v
              ? 'border-indigo-400 bg-indigo-50 text-indigo-800 dark:border-indigo-600 dark:bg-indigo-950 dark:text-indigo-200'
              : 'border-slate-300 text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800'}`}>
            {label}
          </button>
        ))}
      </div>
      <ul className="space-y-2">
        {results.map((r) => <ResultRow key={r.id} r={r} names={names} generation={run.include_generation} />)}
        {results.length === 0 && <li className="text-sm text-slate-500">No questions match this filter.</li>}
      </ul>
    </div>
  )
}
