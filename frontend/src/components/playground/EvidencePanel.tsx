import { useEffect, useRef } from 'react'
import type { AnswerView } from '../../lib/answer'
import type { ContextBlock } from '../../types/api'
import { Badge } from '../ui'

const RELEVANCE_TONE = { relevant: 'green', partial: 'amber', irrelevant: 'red' } as const

function Block({ b, active }: { b: ContextBlock; active: boolean }) {
  const ref = useRef<HTMLLIElement>(null)
  useEffect(() => {
    if (active) ref.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
  }, [active])
  return (
    <li ref={ref} id={`passage-${b.marker}`} data-active={active || undefined}
      className={`rounded-lg border p-3 text-sm ${active ? 'border-indigo-500 ring-2 ring-indigo-500/30' : 'border-slate-200 dark:border-slate-700'}`}>
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <span className="font-semibold text-indigo-600 dark:text-indigo-400">[{b.marker}]</span>
        <span className="font-medium">{b.filename}</span>
        {b.cited ? <Badge tone="green">cited</Badge> : <Badge>not cited</Badge>}
        {b.relevance && <Badge tone={RELEVANCE_TONE[b.relevance]}>{b.relevance}</Badge>}
        {b.truncated && <Badge tone="amber">truncated to fit budget</Badge>}
        <span className="ml-auto text-xs text-slate-500 tabular-nums">~{b.estimated_tokens} tokens · chars {b.start_char}–{b.end_char}</span>
      </div>
      <p className="max-h-48 overflow-y-auto whitespace-pre-wrap text-slate-700 dark:text-slate-300">{b.content}</p>
    </li>
  )
}

const SCORE_ORDER = ['rerank', 'rrf_active', 'rrf_multi', 'rrf', 'dense', 'bm25']

export function EvidencePanel({ view, activeMarker }: { view: AnswerView; activeMarker: number | null }) {
  if (view.source === 'history') {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        History keeps the answer, citations and pipeline timings, but not the full passages or scores. Ask the question again to see them.
      </section>
    )
  }
  const blocks = view.blocks ?? []
  const hits = view.hits ?? []
  const scoreKeys = SCORE_ORDER.filter((k) => hits.some((h) => k in h.scores))

  return (
    <div className="space-y-4">
      <section aria-labelledby="ctx-heading" className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
        <h2 id="ctx-heading" className="mb-3 text-base font-semibold">Context sent to the model <span className="text-sm font-normal text-slate-500">({blocks.length})</span></h2>
        {blocks.length === 0 ? (
          <p className="text-sm text-slate-500">No passages were sent to the model.</p>
        ) : (
          <ol className="space-y-2">{blocks.map((b) => <Block key={b.marker} b={b} active={activeMarker === b.marker} />)}</ol>
        )}
      </section>

      {hits.length > 0 && (
        <section aria-labelledby="hits-heading" className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <h2 id="hits-heading" className="mb-1 text-base font-semibold">Retrieved chunks <span className="text-sm font-normal text-slate-500">({hits.length})</span></h2>
          {view.variants.length > 1 && (
            <ul className="mb-2 text-xs text-slate-500">
              {view.variants.map((v) => <li key={v.name + v.query}><strong>{v.name}</strong>: “{v.query}” ({v.hits} hits)</li>)}
            </ul>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-1.5 pr-3">#</th>
                  <th className="py-1.5 pr-3">File</th>
                  <th className="py-1.5 pr-3">Chunk</th>
                  {scoreKeys.map((k) => <th key={k} className="py-1.5 pr-3">{k === 'bm25' ? 'BM25' : k.toUpperCase().replace('_', ' ')}</th>)}
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {hits.map((h) => (
                  <tr key={`${h.chunk_id}-${h.rank}`} className="border-t border-slate-100 dark:border-slate-800">
                    <td className="py-1.5 pr-3">{h.rank}</td>
                    <td className="py-1.5 pr-3">{h.filename}</td>
                    <td className="py-1.5 pr-3 text-slate-500">{h.chunk_id}</td>
                    {scoreKeys.map((k) => <td key={k} className="py-1.5 pr-3">{k in h.scores ? h.scores[k].toFixed(4) : '–'}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
