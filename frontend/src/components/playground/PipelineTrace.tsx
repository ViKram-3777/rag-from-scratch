import { useState } from 'react'
import { formatMs, stageLabel, stageSource, type PipelineRow } from '../../lib/answer'
import { Badge } from '../ui'

const SOURCE = {
  local: { label: 'local', tone: 'gray', title: 'Implemented in this project (no external model).' },
  model: { label: 'model', tone: 'blue', title: 'Runs an external model (embedding or cross-encoder).' },
  llm: { label: 'LLM', tone: 'indigo', title: 'Calls the LLM. Results labelled LLM-judged come from this.' },
} as const

function detailEntries(span: PipelineRow['span']): [string, unknown][] {
  return Object.entries(span).filter(([k]) => k !== 'stage' && k !== 'ms')
}

export function SpanDetails({ span, className = '' }: { span: PipelineRow['span']; className?: string }) {
  const details = detailEntries(span)
  if (details.length === 0) return null
  return (
    <dl className={`grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-3 gap-y-1 rounded bg-slate-50 p-2 text-xs dark:bg-slate-800/60 ${className}`}>
      {details.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="font-medium text-slate-500">{k}</dt>
          <dd className="min-w-0"><Value v={v} /></dd>
        </div>
      ))}
    </dl>
  )
}

function Value({ v }: { v: unknown }) {
  if (v === null || v === undefined) return <span className="text-slate-400">–</span>
  if (typeof v === 'object') {
    return <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-words text-xs">{JSON.stringify(v, null, 1)}</pre>
  }
  return <span className="break-words">{String(v)}</span>
}

export function PipelineTrace({ rows, totalMs }: { rows: PipelineRow[]; totalMs: number }) {
  const [open, setOpen] = useState<Set<number>>(new Set())
  const toggle = (i: number) =>
    setOpen((s) => { const n = new Set(s); if (n.has(i)) n.delete(i); else n.add(i); return n })
  const ref = Math.max(totalMs, ...rows.map((r) => r.span.ms ?? 0), 1)

  return (
    <section aria-labelledby="trace-heading" className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h2 id="trace-heading" className="text-base font-semibold">Pipeline trace</h2>
        <span className="text-xs text-slate-500">total {formatMs(totalMs)}</span>
      </div>
      {rows.length === 0 ? (
        <p className="text-sm text-slate-500">No trace recorded.</p>
      ) : (
        <ol className="space-y-1">
          {rows.map((r, i) => {
            const src = SOURCE[stageSource(r.span)]
            const details = detailEntries(r.span)
            const hasError = 'error' in r.span
            const ms = r.span.ms
            return (
              <li key={i} style={{ paddingLeft: r.depth * 16 }}>
                <button type="button" onClick={() => toggle(i)} aria-expanded={open.has(i)} disabled={details.length === 0}
                  className="group flex w-full items-center gap-2 rounded px-1.5 py-1 text-left text-sm hover:bg-slate-50 disabled:cursor-default disabled:hover:bg-transparent dark:hover:bg-slate-800">
                  <span className="w-3 text-xs text-slate-400">{details.length ? (open.has(i) ? '▾' : '▸') : ''}</span>
                  <span className={`min-w-0 flex-1 truncate ${r.depth ? 'text-slate-600 dark:text-slate-300' : 'font-medium'}`}>
                    {stageLabel(r.span.stage)}
                    {typeof r.span.variant === 'string' && r.span.variant !== 'original' && (
                      <span className="ml-1 text-xs text-slate-500">({r.span.variant})</span>
                    )}
                  </span>
                  {hasError && <Badge tone="red">error</Badge>}
                  <span title={src.title}><Badge tone={src.tone}>{src.label}</Badge></span>
                  <span className="hidden w-28 sm:block" aria-hidden="true">
                    {typeof ms === 'number' && (
                      <span className="block h-1.5 rounded bg-indigo-500/80" style={{ width: `${Math.max(2, (ms / ref) * 100)}%` }} />
                    )}
                  </span>
                  <span className="w-16 text-right text-xs tabular-nums text-slate-500">{typeof ms === 'number' ? formatMs(ms) : ''}</span>
                </button>
                {open.has(i) && <SpanDetails span={r.span} className="mb-2 ml-6 mt-1" />}
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
