import { useMemo, useState } from 'react'
import { useRunDetails, useRuns } from '../../hooks/queries'
import {
  bestValue, configSummary, formatCost, formatPct, metricDef, metricsFor, metricValue, questionBreakdown, type MetricKey,
} from '../../lib/evaluation'
import { formatMs } from '../../lib/answer'
import type { EvalRun, EvalRunDetail } from '../../types/api'
import { Badge, EmptyState, ErrorBanner, Spinner } from '../ui'
import { MetricBars } from './MetricBars'

function noteFor(run: EvalRun, k: MetricKey): string | undefined {
  const def = metricDef(k)
  if (def.kind !== 'retrieval' && !run.include_generation) return 'retrieval only'
  if (def.kind === 'retrieval' && run.metrics) return `${run.metrics.labelled} labelled question${run.metrics.labelled === 1 ? '' : 's'}`
  if (def.kind === 'llm' && run.metrics?.judged != null) return `${run.metrics.judged} answer${run.metrics.judged === 1 ? '' : 's'} judged`
  return undefined
}

function SummaryTable({ runs, keys }: { runs: EvalRun[]; keys: MetricKey[] }) {
  const extra: { label: string; get: (r: EvalRun) => string }[] = [
    { label: 'Questions (errors)', get: (r) => `${r.metrics?.questions ?? 0} (${r.metrics?.errors ?? 0})` },
    { label: 'Mean latency', get: (r) => (r.metrics?.mean_latency_ms == null ? '–' : formatMs(r.metrics.mean_latency_ms)) },
    { label: 'LLM calls', get: (r) => String(r.metrics?.llm_calls ?? 0) },
    { label: 'Tokens (in / out)', get: (r) => `${r.metrics?.prompt_tokens ?? 0} / ${r.metrics?.completion_tokens ?? 0}` },
    { label: 'Estimated cost', get: (r) => formatCost(r.metrics?.estimated_cost_usd) },
  ]
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">Metrics by run</caption>
        <thead className="border-b border-slate-200 text-xs text-slate-500 dark:border-slate-800">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium uppercase">Metric</th>
            {runs.map((r) => <th key={r.id} scope="col" className="whitespace-nowrap px-3 py-2 text-right font-semibold text-slate-700 dark:text-slate-200">{r.name}</th>)}
          </tr>
        </thead>
        <tbody>
          {keys.map((k) => {
            const def = metricDef(k)
            const best = bestValue(runs, k)
            return (
              <tr key={k} className="border-t border-slate-100 dark:border-slate-800">
                <th scope="row" className="px-3 py-1.5 font-normal">
                  {def.label}{def.kind === 'llm' && <span className="ml-1 text-xs text-amber-700 dark:text-amber-300">(LLM-judged)</span>}
                </th>
                {runs.map((r) => {
                  const v = metricValue(r.metrics, k)
                  const isBest = v != null && v === best
                  return (
                    <td key={r.id} className={`px-3 py-1.5 text-right tabular-nums ${isBest ? 'font-semibold' : ''}`}>
                      {def.kind !== 'retrieval' && !r.include_generation ? <span className="text-slate-400">n/a</span> : formatPct(v)}
                      {isBest && <span className="sr-only"> (best)</span>}
                    </td>
                  )
                })}
              </tr>
            )
          })}
          {extra.map((row) => (
            <tr key={row.label} className="border-t border-slate-100 text-slate-600 dark:border-slate-800 dark:text-slate-300">
              <th scope="row" className="px-3 py-1.5 font-normal">{row.label}</th>
              {runs.map((r) => <td key={r.id} className="px-3 py-1.5 text-right tabular-nums">{row.get(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="border-t border-slate-100 px-3 py-2 text-xs text-slate-500 dark:border-slate-800">Bold marks the best run for each metric (none when all runs tie).</p>
    </div>
  )
}

function Breakdown({ runs, keys }: { runs: EvalRunDetail[]; keys: MetricKey[] }) {
  const [metric, setMetric] = useState<MetricKey>('mrr')
  const [onlyDiff, setOnlyDiff] = useState(true)
  const rows = useMemo(() => questionBreakdown(runs, metric), [runs, metric])
  const shown = onlyDiff ? rows.filter((r) => (r.spread ?? 0) > 0 || r.errors.some(Boolean)) : rows
  const def = metricDef(metric)
  return (
    <section className="space-y-3" aria-labelledby="breakdown-title">
      <div className="flex flex-wrap items-center gap-3">
        <h3 id="breakdown-title" className="text-base font-semibold">Per question</h3>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-slate-500">Metric</span>
          <select className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-700 dark:bg-slate-900"
            value={metric} onChange={(e) => setMetric(e.target.value as MetricKey)}>
            {keys.map((k) => <option key={k} value={k}>{metricDef(k).label}{metricDef(k).kind === 'llm' ? ' (LLM-judged)' : ''}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={onlyDiff} onChange={(e) => setOnlyDiff(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
          Only questions where runs differ
        </label>
        <span className="ml-auto text-xs text-slate-500">{shown.length} of {rows.length} questions</span>
      </div>
      {shown.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500 dark:border-slate-700">
          {rows.length ? `All runs scored the same ${def.label} on every question.` : 'No results yet.'}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">{def.label} per question and run</caption>
            <thead className="border-b border-slate-200 text-xs text-slate-500 dark:border-slate-800">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium uppercase">Question</th>
                {runs.map((r) => <th key={r.id} scope="col" className="whitespace-nowrap px-3 py-2 text-right font-semibold text-slate-700 dark:text-slate-200">{r.name}</th>)}
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => {
                const vals = row.values.filter((v): v is number => v != null)
                const top = vals.length > 1 ? (def.higherIsBetter ? Math.max(...vals) : Math.min(...vals)) : null
                return (
                  <tr key={row.key} className="border-t border-slate-100 dark:border-slate-800">
                    <th scope="row" className="max-w-md px-3 py-1.5 font-normal">{row.question}</th>
                    {row.values.map((v, i) => (
                      <td key={runs[i].id} className={`px-3 py-1.5 text-right tabular-nums ${v != null && v === top && (row.spread ?? 0) > 0 ? 'font-semibold' : ''}`}>
                        {row.errors[i] ? <span className="text-red-600 dark:text-red-400" title={row.errors[i]!}>error</span> : formatPct(v, 0)}
                      </td>
                    ))}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export function CompareTab({ datasetId, runIds, onChange, onOpenRun }: {
  datasetId: number; runIds: number[]; onChange: (ids: number[]) => void; onOpenRun: (id: number) => void
}) {
  const runsQ = useRuns(datasetId)
  const available = (runsQ.data ?? []).filter((r) => r.metrics)
  const ids = runIds.filter((id) => available.some((r) => r.id === id))
  const details = useRunDetails(ids)
  const loaded = details.map((d) => d.data).filter((d): d is EvalRunDetail => !!d)
  const failed = details.find((d) => d.isError)
  // keep the chosen order stable (oldest first) so a run keeps its row position as others are toggled
  const runs = [...loaded].sort((a, b) => a.id - b.id)
  const keys = metricsFor(runs)
  const toggle = (id: number) => onChange(ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id])

  if (runsQ.isLoading) return <div className="flex justify-center py-8"><Spinner /></div>
  if (runsQ.isError) return <ErrorBanner message={runsQ.error.message} onRetry={() => runsQ.refetch()} />
  if (available.length < 2) {
    return <EmptyState title="Nothing to compare yet" description="Finish at least two runs (try “Compare strategies” on the Runs tab)." />
  }

  return (
    <div className="space-y-6">
      <fieldset className="flex flex-wrap items-center gap-2">
        <legend className="sr-only">Runs to compare</legend>
        <span className="mr-1 text-sm text-slate-500">Runs:</span>
        {available.map((r) => (
          <label key={r.id} className={`flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-sm ${ids.includes(r.id)
            ? 'border-indigo-400 bg-indigo-50 text-indigo-800 dark:border-indigo-600 dark:bg-indigo-950 dark:text-indigo-200'
            : 'border-slate-300 text-slate-600 dark:border-slate-700 dark:text-slate-300'}`}>
            <input type="checkbox" className="sr-only" checked={ids.includes(r.id)} onChange={() => toggle(r.id)} />
            <span aria-hidden>{ids.includes(r.id) ? '✓' : '+'}</span>{r.name}
          </label>
        ))}
      </fieldset>

      {ids.length < 2 && <p className="text-sm text-slate-500">Pick at least two runs to compare.</p>}
      {failed?.error && <ErrorBanner message={failed.error.message} />}
      {ids.length >= 2 && loaded.length < ids.length && !failed && <div className="flex justify-center py-8"><Spinner /></div>}

      {ids.length >= 2 && loaded.length === ids.length && (
        <>
          <ul className="space-y-1 text-xs text-slate-500">
            {runs.map((r) => (
              <li key={r.id}>
                <button type="button" className="font-medium text-indigo-600 hover:underline dark:text-indigo-400" onClick={() => onOpenRun(r.id)}>{r.name}</button>
                : {configSummary(r.config, r.include_generation)}
                {r.status !== 'done' && <> · <Badge tone="amber">{r.status}: {r.done}/{r.total} questions</Badge></>}
              </li>
            ))}
          </ul>
          <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
            {keys.map((k) => (
              <MetricBars key={k} metric={metricDef(k)} best={bestValue(runs, k)}
                rows={runs.map((r) => ({ id: r.id, name: r.name, value: metricValue(r.metrics, k), note: noteFor(r, k) }))} />
            ))}
          </div>
          <SummaryTable runs={runs} keys={keys} />
          <Breakdown runs={runs} keys={keys} />
        </>
      )}
    </div>
  )
}
