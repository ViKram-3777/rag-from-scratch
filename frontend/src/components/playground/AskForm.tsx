import { useState, type FormEvent } from 'react'
import { useRerankModels } from '../../hooks/queries'
import {
  DEFAULT_ASK_OPTIONS, LIMITS, MAX_QUERY_CHARS, METHODS, MODES, STRATEGIES, validateAsk, type AskOptions,
} from '../../lib/askOptions'
import type { AskMode, RelevanceFilter, SearchMethod, TranslationStrategy } from '../../types/api'
import { Button, Field, inputClass } from '../ui'

type NumKey = keyof typeof LIMITS

function Num({ k, o, set, hint }: { k: NumKey; o: AskOptions; set: (p: Partial<AskOptions>) => void; hint?: string }) {
  const lim = LIMITS[k]
  const id = `ask-${k}`
  const [text, setText] = useState(String(o[k]))
  const shown = Number(text) === o[k] || (text === '' && Number.isNaN(o[k])) ? text : String(o[k])
  return (
    <Field label={lim.label} htmlFor={id} hint={hint}>
      <input id={id} type="number" className={inputClass} min={lim.min} max={lim.max}
        step={lim.integer ? 1 : 0.05} value={shown}
        onChange={(e) => { setText(e.target.value); set({ [k]: e.target.value === '' ? NaN : Number(e.target.value) }) }} />
    </Field>
  )
}

function Check({ id, label, checked, onChange, hint }: {
  id: string; label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string
}) {
  return (
    <div>
      <label htmlFor={id} className="flex items-center gap-2 text-sm font-medium">
        <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)}
          className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
        {label}
      </label>
      {hint && <p className="mt-0.5 pl-6 text-xs text-slate-500 dark:text-slate-400">{hint}</p>}
    </div>
  )
}

export function AskForm({ options, onOptionsChange, onSubmit, busy, onCancel }: {
  options: AskOptions
  onOptionsChange: (o: AskOptions) => void
  onSubmit: (query: string) => void
  busy: boolean
  onCancel: () => void
}) {
  const [query, setQuery] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [touched, setTouched] = useState(false)
  const rerankers = useRerankModels()
  const o = options
  const set = (p: Partial<AskOptions>) => onOptionsChange({ ...o, ...p })
  const errors = validateAsk(query, o)
  const visibleErrors = touched ? errors : errors.filter((e) => e !== 'Enter a question.')
  const mode = MODES.find((m) => m.value === o.mode)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    setTouched(true)
    if (errors.length === 0 && !busy) onSubmit(query)
  }

  return (
    <form onSubmit={submit} noValidate className="@container space-y-4 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <Field label="Question" htmlFor="ask-query" hint={`${query.trim().length} / ${MAX_QUERY_CHARS} · Ctrl+Enter to ask`}>
        <textarea id="ask-query" rows={3} className={inputClass} value={query} placeholder="Ask something your documents can answer…"
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit(e) }} />
      </Field>

      <div className="grid gap-3 @sm:grid-cols-2 @2xl:grid-cols-4">
        <Field label="Mode" htmlFor="ask-mode">
          <select id="ask-mode" className={inputClass} value={o.mode} onChange={(e) => set({ mode: e.target.value as AskMode })}>
            {MODES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </select>
        </Field>
        <Field label="Retrieval" htmlFor="ask-method">
          <select id="ask-method" className={inputClass} value={o.method} onChange={(e) => set({ method: e.target.value as SearchMethod })}>
            {METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </select>
        </Field>
        <Field label="Query translation" htmlFor="ask-strategy">
          <select id="ask-strategy" className={inputClass} value={o.strategy}
            onChange={(e) => set({ strategy: e.target.value as TranslationStrategy })}>
            {STRATEGIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </Field>
        <Field label="Reranker" htmlFor="ask-rerank" hint={rerankers.isError ? 'Could not load rerankers.' : undefined}>
          <select id="ask-rerank" className={inputClass} value={o.rerank} onChange={(e) => set({ rerank: e.target.value })}>
            <option value="">None</option>
            {(rerankers.data ?? []).map((r) => <option key={r.name} value={r.name} title={r.description}>{r.name}</option>)}
          </select>
        </Field>
      </div>
      {mode && <p className="-mt-1 text-xs text-slate-500 dark:text-slate-400">{mode.hint}</p>}

      <div>
        <button type="button" aria-expanded={showAdvanced} onClick={() => setShowAdvanced((v) => !v)}
          className="text-sm font-medium text-indigo-600 hover:underline dark:text-indigo-400">
          {showAdvanced ? '▾' : '▸'} Advanced options
        </button>
        {showAdvanced && (
          <div className="mt-3 space-y-4">
            <fieldset className="grid gap-3 @sm:grid-cols-2 @2xl:grid-cols-4">
              <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Retrieval</legend>
              <Num k="topK" o={o} set={set} />
              {o.rerank && <Num k="rerankTopN" o={o} set={set} hint="Candidates rescored by the cross-encoder." />}
              <Num k="window" o={o} set={set} hint="Neighbouring chunks added on each side." />
              <div className="space-y-2 pt-6">
                <Check id="ask-parents" label="Expand to parent chunks" checked={o.expandParents} onChange={(v) => set({ expandParents: v })} />
                <Check id="ask-selfquery" label="Self-query filters" checked={o.selfQuery} onChange={(v) => set({ selfQuery: v })}
                  hint="Derive metadata filters from the question (LLM)." />
                <Check id="ask-active" label="Active retrieval" checked={o.active} onChange={(v) => set({ active: v })}
                  hint="Search again with follow-up queries until the evidence is sufficient." />
              </div>
              {o.active && <Num k="activeRounds" o={o} set={set} />}
            </fieldset>
            <fieldset className="grid gap-3 @sm:grid-cols-2 @2xl:grid-cols-4">
              <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Generation</legend>
              <Num k="temperature" o={o} set={set} />
              <Num k="maxAnswerTokens" o={o} set={set} />
              <Num k="contextTokenBudget" o={o} set={set} hint="Estimated tokens for the passages." />
              <Num k="maxContextBlocks" o={o} set={set} />
              <Field label="Relevance filter" htmlFor="ask-relevance"
                hint={o.mode === 'standard' ? undefined : 'Self-RAG and CRAG always grade with the LLM.'}>
                <select id="ask-relevance" className={inputClass} value={o.relevanceFilter} disabled={o.mode !== 'standard'}
                  onChange={(e) => set({ relevanceFilter: e.target.value as RelevanceFilter })}>
                  <option value="none">None</option>
                  <option value="heuristic">Heuristic (local)</option>
                  <option value="llm">LLM-judged</option>
                </select>
              </Field>
              <Field label="Support check" htmlFor="ask-verify" hint="LLM-judged check that claims are backed by the passages.">
                <select id="ask-verify" className={inputClass} value={o.verifySupport}
                  onChange={(e) => set({ verifySupport: e.target.value as AskOptions['verifySupport'] })}>
                  <option value="default">Default ({o.mode === 'self_rag' ? 'on' : 'off'} for this mode)</option>
                  <option value="on">On</option>
                  <option value="off">Off</option>
                </select>
              </Field>
              <Num k="maxRegenerations" o={o} set={set} hint="Retries after missing citations or unsupported claims." />
              {o.mode === 'crag' && <Num k="maxCorrections" o={o} set={set} hint="Corrective retrievals: rewrite, step-back, multi-query." />}
            </fieldset>
            <Button size="sm" variant="ghost" onClick={() => onOptionsChange(DEFAULT_ASK_OPTIONS)}>Reset to defaults</Button>
          </div>
        )}
      </div>

      {visibleErrors.length > 0 && (
        <ul role="alert" className="list-disc space-y-0.5 pl-5 text-xs text-red-600 dark:text-red-400">
          {visibleErrors.map((e) => <li key={e}>{e}</li>)}
        </ul>
      )}

      <div className="flex items-center gap-2">
        <Button type="submit" loading={busy} disabled={busy || (touched && errors.length > 0)}>Ask</Button>
        {busy && <Button variant="secondary" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  )
}
