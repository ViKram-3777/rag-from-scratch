import { useState, type FormEvent } from 'react'
import { useCancelRun, useCreateRuns, useDeleteRun, useRerankModels, useRuns } from '../../hooks/queries'
import { DEFAULT_ASK_OPTIONS, loadAskOptions, METHODS, MODES, STRATEGIES, validateAsk, type AskOptions } from '../../lib/askOptions'
import { configFromAskOptions, configSummary, formatPct, PRESETS } from '../../lib/evaluation'
import { formatDate } from '../../lib/format'
import type { EvalRun, NewEvalRun, RunStatus } from '../../types/api'
import { Badge, Button, ConfirmDialog, EmptyState, ErrorBanner, Field, inputClass, Spinner } from '../ui'

const STATUS: Record<RunStatus, { label: string; tone: 'gray' | 'blue' | 'green' | 'red' | 'amber' }> = {
  queued: { label: 'Queued', tone: 'gray' },
  running: { label: 'Running', tone: 'blue' },
  done: { label: 'Done', tone: 'green' },
  failed: { label: 'Failed', tone: 'red' },
  cancelled: { label: 'Cancelled', tone: 'amber' },
}

export function RunStatusBadge({ run }: { run: EvalRun }) {
  const s = STATUS[run.status] ?? { label: run.status, tone: 'gray' as const }
  return <Badge tone={s.tone}>{s.label}</Badge>
}

export function RunProgress({ run }: { run: EvalRun }) {
  const pct = run.total ? Math.round((run.done / run.total) * 100) : 0
  return (
    <div className="flex items-center gap-2" role="progressbar" aria-label={`${run.name} progress`}
      aria-valuemin={0} aria-valuemax={run.total} aria-valuenow={run.done}>
      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700">
        <div className="h-full rounded-full bg-indigo-500 transition-all" style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs tabular-nums text-slate-500">{run.done}/{run.total}</span>
    </div>
  )
}

const selectClass = `${inputClass} py-1.5`

function NewRunForm({ kbId, datasetId, onCreated }: { kbId: number; datasetId: number; onCreated: (runs: EvalRun[]) => void }) {
  const create = useCreateRuns(kbId, datasetId)
  const rerankers = useRerankModels()
  const [kind, setKind] = useState<'presets' | 'custom'>('presets')
  const [picked, setPicked] = useState<Set<string>>(new Set(['dense', 'sparse', 'hybrid', 'hybrid_rerank']))
  const [opts, setOpts] = useState<AskOptions>(DEFAULT_ASK_OPTIONS)
  const [name, setName] = useState('')
  const [generation, setGeneration] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const set = <K extends keyof AskOptions>(k: K, v: AskOptions[K]) => setOpts((o) => ({ ...o, [k]: v }))

  const togglePreset = (id: string) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    let runs: NewEvalRun[]
    if (kind === 'presets') {
      if (picked.size === 0) { setErrors(['Pick at least one configuration.']); return }
      runs = PRESETS.filter((p) => picked.has(p.id)).map((p) => ({
        name: p.label + (generation ? ' + answers' : ''), include_generation: generation, config: p.config,
      }))
    } else {
      const errs = validateAsk('placeholder', opts)
      if (name.length > 200) errs.push('The name must be at most 200 characters.')
      if (errs.length) { setErrors(errs); return }
      runs = [{ name: name.trim() || undefined, include_generation: generation, config: configFromAskOptions(opts) }]
    }
    setErrors([])
    create.mutate(runs, { onSuccess: onCreated })
  }

  const llmPresets = PRESETS.filter((p) => picked.has(p.id) && p.config.strategy && p.config.strategy !== 'none')

  return (
    <form onSubmit={submit} noValidate className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex flex-wrap gap-4 text-sm" role="radiogroup" aria-label="Run type">
        {([['presets', 'Compare strategies'], ['custom', 'Custom configuration']] as const).map(([v, label]) => (
          <label key={v} className="flex cursor-pointer items-center gap-2">
            <input type="radio" name="run-kind" checked={kind === v} onChange={() => setKind(v)} className="text-indigo-600 focus:ring-indigo-500" />
            {label}
          </label>
        ))}
      </div>

      {kind === 'presets' ? (
        <fieldset>
          <legend className="mb-2 text-sm text-slate-600 dark:text-slate-300">One run per ticked configuration. They queue and run one after another.</legend>
          <div className="grid gap-2 @container sm:grid-cols-2 lg:grid-cols-3">
            {PRESETS.map((p) => (
              <label key={p.id} className="flex cursor-pointer items-start gap-2 rounded-lg border border-slate-200 p-2.5 text-sm hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800">
                <input type="checkbox" checked={picked.has(p.id)} onChange={() => togglePreset(p.id)}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
                <span><span className="font-medium">{p.label}</span><span className="block text-xs text-slate-500">{p.description}</span></span>
              </label>
            ))}
          </div>
          {llmPresets.length > 0 && <p className="mt-2 text-xs text-slate-500">{llmPresets.map((p) => p.label).join(', ')} call the LLM once per question to generate query variants.</p>}
        </fieldset>
      ) : (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Run name (optional)" htmlFor="run-name">
              <input id="run-name" className={selectClass} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Hybrid top 8" />
            </Field>
            <Field label="Search method" htmlFor="run-method">
              <select id="run-method" className={selectClass} value={opts.method} onChange={(e) => set('method', e.target.value as AskOptions['method'])}>
                {METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
              </select>
            </Field>
            <Field label="Query translation" htmlFor="run-strategy">
              <select id="run-strategy" className={selectClass} value={opts.strategy} onChange={(e) => set('strategy', e.target.value as AskOptions['strategy'])}>
                {STRATEGIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
              </select>
            </Field>
            <Field label="Top K" htmlFor="run-topk">
              <input id="run-topk" type="number" min={1} max={50} className={selectClass} value={Number.isNaN(opts.topK) ? '' : opts.topK}
                onChange={(e) => set('topK', e.target.valueAsNumber)} />
            </Field>
            <Field label="Reranker" htmlFor="run-rerank">
              <select id="run-rerank" className={selectClass} value={opts.rerank} onChange={(e) => set('rerank', e.target.value)}>
                <option value="">None</option>
                {(rerankers.data ?? []).map((r) => <option key={r.name} value={r.name}>{r.name}</option>)}
              </select>
            </Field>
            {generation && (
              <Field label="Answer mode" htmlFor="run-mode">
                <select id="run-mode" className={selectClass} value={opts.mode} onChange={(e) => set('mode', e.target.value as AskOptions['mode'])}>
                  {MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                </select>
              </Field>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={opts.selfQuery} onChange={(e) => set('selfQuery', e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
              Self-query filters
            </label>
            <Button size="sm" variant="secondary" onClick={() => setOpts(loadAskOptions())}>Copy my Playground settings</Button>
            <Button size="sm" variant="ghost" onClick={() => setOpts(DEFAULT_ASK_OPTIONS)}>Reset</Button>
          </div>
          <p className="text-xs text-slate-500">
            Will run: <span className="font-medium text-slate-700 dark:text-slate-300">{configSummary(configFromAskOptions(opts), generation)}</span>.
            Other Playground settings (context, active retrieval, answer limits) are included when copied.
          </p>
        </div>
      )}

      <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/50">
        <label className="flex cursor-pointer items-center gap-2 text-sm font-medium">
          <input type="checkbox" checked={generation} onChange={(e) => setGeneration(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
          Also generate and judge answers
        </label>
        <p className="mt-1 text-xs text-slate-500">
          {generation
            ? 'Each question is answered by the LLM, then judged twice for faithfulness and relevancy: at least 3 LLM calls per question. With a local model this can take several minutes per run.'
            : 'Off: only retrieval is measured (hit rate, MRR, nDCG, recall, precision). This is fast and needs no LLM unless a strategy uses one.'}
        </p>
      </div>

      {errors.length > 0 && <ErrorBanner message={errors.join(' ')} />}
      {create.isError && <ErrorBanner message={create.error.message} />}
      <div className="flex justify-end">
        <Button type="submit" loading={create.isPending}>
          {kind === 'presets' ? `Start ${picked.size} run${picked.size === 1 ? '' : 's'}` : 'Start run'}
        </Button>
      </div>
    </form>
  )
}

export function RunsTab({ kbId, datasetId, questionCount, onOpenRun, onCompare }: {
  kbId: number; datasetId: number; questionCount: number
  onOpenRun: (id: number) => void; onCompare: (ids: number[]) => void
}) {
  const runsQ = useRuns(datasetId)
  const cancel = useCancelRun(kbId, datasetId)
  const del = useDeleteRun(kbId, datasetId)
  const [showForm, setShowForm] = useState(false)
  const [deleting, setDeleting] = useState<EvalRun | null>(null)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const runs = runsQ.data ?? []
  const comparable = runs.filter((r) => r.metrics)
  const toggle = (id: number) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const chosen = comparable.filter((r) => selected.has(r.id)).map((r) => r.id)

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => setShowForm((v) => !v)} disabled={questionCount === 0} aria-expanded={showForm}>
          {showForm ? 'Hide new run' : 'New run'}
        </Button>
        <Button variant="secondary" disabled={chosen.length < 2} onClick={() => onCompare(chosen)}>
          Compare selected{chosen.length ? ` (${chosen.length})` : ''}
        </Button>
        {questionCount === 0 && <span className="text-sm text-slate-500">Add questions before starting a run.</span>}
      </div>
      {showForm && <NewRunForm kbId={kbId} datasetId={datasetId} onCreated={(created) => {
        setShowForm(false)
        setSelected(new Set(created.map((r) => r.id)))
      }} />}

      {runsQ.isLoading && <div className="flex justify-center py-8"><Spinner /></div>}
      {runsQ.isError && <ErrorBanner message={runsQ.error.message} onRetry={() => runsQ.refetch()} />}
      {runsQ.data && runs.length === 0 && (
        <EmptyState title="No runs yet" description="Start a run to measure how well this knowledge base answers the dataset." />
      )}
      {runs.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="w-8 px-3 py-2"><span className="sr-only">Select</span></th>
                <th className="px-3 py-2">Run</th><th className="px-3 py-2">Status</th>
                <th className="whitespace-nowrap px-3 py-2 text-right">Hit rate</th><th className="px-3 py-2 text-right">MRR</th>
                <th className="px-3 py-2 text-right">nDCG</th><th className="px-3 py-2 text-right" title="LLM-judged">Faithfulness*</th>
                <th className="px-3 py-2"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} className="border-t border-slate-100 align-top dark:border-slate-800">
                  <td className="px-3 py-2">
                    <input type="checkbox" aria-label={`Select ${r.name} for comparison`} disabled={!r.metrics}
                      checked={selected.has(r.id)} onChange={() => toggle(r.id)}
                      className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500 disabled:opacity-40" />
                  </td>
                  <td className="min-w-[12rem] max-w-xs px-3 py-2">
                    <button type="button" onClick={() => onOpenRun(r.id)} className="text-left font-medium text-indigo-600 hover:underline dark:text-indigo-400">{r.name}</button>
                    <p className="text-xs text-slate-500">{configSummary(r.config, r.include_generation)}</p>
                    <p className="text-xs text-slate-400">{formatDate(r.created_at)}</p>
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-col gap-1">
                      <RunStatusBadge run={r} />
                      {(r.status === 'running' || r.status === 'queued') && <RunProgress run={r} />}
                      {r.error && <span className="text-xs text-red-600 dark:text-red-400">{r.error}</span>}
                      {r.metrics && r.metrics.errors > 0 && <span className="text-xs text-amber-700 dark:text-amber-300">{r.metrics.errors} question error(s)</span>}
                    </div>
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">{formatPct(r.metrics?.hit_rate)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{formatPct(r.metrics?.mrr)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{formatPct(r.metrics?.ndcg)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{r.include_generation ? formatPct(r.metrics?.faithfulness) : <span className="text-slate-400">n/a</span>}</td>
                  <td className="whitespace-nowrap px-3 py-2 text-right">
                    <Button size="sm" variant="ghost" onClick={() => onOpenRun(r.id)}>Results</Button>
                    {(r.status === 'running' || r.status === 'queued')
                      ? <Button size="sm" variant="ghost" loading={cancel.isPending && cancel.variables === r.id} onClick={() => cancel.mutate(r.id)}>Cancel</Button>
                      : <Button size="sm" variant="ghost" onClick={() => setDeleting(r)} aria-label={`Delete ${r.name}`}>Delete</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="border-t border-slate-100 px-3 py-2 text-xs text-slate-500 dark:border-slate-800">
            Retrieval metrics are averaged over questions with labelled documents. *Faithfulness is LLM-judged.
          </p>
        </div>
      )}
      {cancel.isError && <ErrorBanner message={cancel.error.message} />}
      {deleting && (
        <ConfirmDialog title="Delete run?" confirmLabel="Delete" busy={del.isPending}
          error={del.isError ? del.error.message : null}
          message={`“${deleting.name}” and its per-question results will be permanently deleted.`}
          onCancel={() => { setDeleting(null); del.reset() }}
          onConfirm={() => del.mutate(deleting.id, { onSuccess: () => { setDeleting(null); setSelected((s) => { const n = new Set(s); n.delete(deleting.id); return n }) } })} />
      )}
    </div>
  )
}
