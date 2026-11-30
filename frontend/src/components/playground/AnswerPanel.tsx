import { Fragment } from 'react'
import { Link } from 'react-router-dom'
import {
  abstainReasonText, formatCost, formatMs, MODE_LABELS, splitCitations, statusInfo, type AnswerView,
} from '../../lib/answer'
import { formatDate } from '../../lib/format'
import { Badge } from '../ui'

function Stat({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <div title={title} className="min-w-0">
      <dt className="text-xs text-slate-500 dark:text-slate-400">{label}</dt>
      <dd className="truncate text-sm font-medium tabular-nums">{value}</dd>
    </div>
  )
}

const SUPPORT_TONE: Record<string, 'green' | 'amber' | 'red'> = {
  supported: 'green', partially_supported: 'amber', not_supported: 'red',
}

export function AnswerPanel({ view, activeMarker, onCite, pipelineHref }: {
  view: AnswerView; activeMarker: number | null; onCite: (marker: number) => void; pipelineHref?: string
}) {
  const status = statusInfo(view.status)
  const citedMarkers = new Set(view.citations.map((c) => c.marker))
  const reason = abstainReasonText(view.abstainReason)

  return (
    <section aria-labelledby="answer-heading" className="@container space-y-4 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="answer-heading" className="text-base font-semibold">Answer</h2>
        <span title={status.hint}><Badge tone={status.tone}>{status.label}</Badge></span>
        <Badge tone="indigo">{MODE_LABELS[view.mode] ?? view.mode}</Badge>
        {view.verified && <span title="An LLM judge confirmed the claims are supported by the cited passages."><Badge tone="green">Verified (LLM-judged)</Badge></span>}
        {view.supportLevel && !view.verified && (
          <span title={view.supportSource === 'llm' ? 'LLM-judged' : 'Heuristic check (lexical overlap), not a judge'}>
            <Badge tone={SUPPORT_TONE[view.supportLevel] ?? 'gray'}>
              {view.supportLevel.replace(/_/g, ' ')} ({view.supportSource === 'llm' ? 'LLM-judged' : 'heuristic'})
            </Badge>
          </span>
        )}
        <span className="ml-auto flex items-center gap-3 text-xs text-slate-500">
          {view.source === 'history' && view.createdAt && <span>Saved {formatDate(view.createdAt)}</span>}
          {pipelineHref && <Link to={pipelineHref} className="font-medium text-indigo-600 hover:underline dark:text-indigo-400">View pipeline →</Link>}
        </span>
      </div>

      <p className="text-sm font-medium text-slate-600 dark:text-slate-300">“{view.question}”</p>
      {view.effectiveQuery && view.effectiveQuery !== view.question && (
        <p className="-mt-2 text-xs text-slate-500">Searched as: “{view.effectiveQuery}”</p>
      )}

      <div className="whitespace-pre-wrap text-[15px] leading-relaxed" data-testid="answer-text">
        {splitCitations(view.answer).map((seg, i) =>
          seg.type === 'text' ? (
            <Fragment key={i}>{seg.text}</Fragment>
          ) : citedMarkers.has(seg.marker) ? (
            <button key={i} type="button" onClick={() => onCite(seg.marker)}
              aria-label={`Show source ${seg.marker}`} aria-pressed={activeMarker === seg.marker}
              className={`mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded px-1 align-text-top text-xs font-semibold ${
                activeMarker === seg.marker ? 'bg-indigo-600 text-white' : 'bg-indigo-100 text-indigo-700 hover:bg-indigo-200 dark:bg-indigo-950 dark:text-indigo-300'}`}>
              {seg.marker}
            </button>
          ) : (
            <span key={i} className="text-slate-400">[{seg.marker}]</span>
          ),
        )}
      </div>
      {reason && <p className="text-sm text-amber-700 dark:text-amber-300">Why: {reason}</p>}

      {view.unsupportedClaims.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm dark:border-amber-900 dark:bg-amber-950">
          <p className="font-medium text-amber-800 dark:text-amber-200">Claims the support check could not confirm</p>
          <ul className="mt-1 list-disc pl-5 text-amber-800 dark:text-amber-200">
            {view.unsupportedClaims.map((c) => <li key={c}>{c}</li>)}
          </ul>
        </div>
      )}

      {view.citations.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold">Sources</h3>
          <ol className="space-y-2">
            {view.citations.map((c) => (
              <li key={c.marker}>
                <button type="button" onClick={() => onCite(c.marker)}
                  className={`w-full rounded-lg border p-2.5 text-left text-sm transition ${
                    activeMarker === c.marker ? 'border-indigo-500 bg-indigo-50 dark:bg-indigo-950/50' : 'border-slate-200 hover:border-slate-300 dark:border-slate-700'}`}>
                  <span className="mr-2 font-semibold text-indigo-600 dark:text-indigo-400">[{c.marker}]</span>
                  <span className="font-medium">{c.filename}</span>
                  <span className="ml-2 text-xs text-slate-500">chars {c.start_char}–{c.end_char}</span>
                  <span className="mt-1 block line-clamp-3 text-slate-600 dark:text-slate-300">{c.snippet}</span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}

      {view.warnings.length > 0 && (
        <ul aria-label="Warnings" className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200">
          {view.warnings.map((w) => <li key={w}>⚠ {w}</li>)}
        </ul>
      )}

      {view.correction && (
        <div className="text-sm">
          <h3 className="mb-1 font-semibold">Corrective retrieval</h3>
          <p className="text-slate-600 dark:text-slate-300">
            Retrieval quality: <strong>{view.correction.initial}</strong> → <strong>{view.correction.final}</strong>
            {view.correction.corrections.length === 0 && ' (no corrections needed)'}
          </p>
          {view.correction.corrections.length > 0 && (
            <ol className="mt-1 list-decimal pl-5 text-slate-600 dark:text-slate-300">
              {view.correction.corrections.map((c, i) => (
                <li key={i}>{c.action.replace(/_/g, ' ')}: “{c.effective_query}”, {c.new_blocks} new passage(s), quality {c.quality_after}</li>
              ))}
            </ol>
          )}
        </div>
      )}

      <dl className="grid grid-cols-2 gap-3 border-t border-slate-200 pt-3 @md:grid-cols-3 @3xl:grid-cols-6 dark:border-slate-800">
        <Stat label="Latency" value={formatMs(view.latencyMs)} />
        <Stat label="LLM calls" value={String(view.llmCalls)} />
        <Stat label="Tokens in / out" value={`${view.promptTokens} / ${view.completionTokens}`}
          title={view.tokensEstimated ? 'Some counts are estimated (the provider did not report usage).' : undefined} />
        <Stat label="Est. cost" value={formatCost(view.costUsd)} title="Based on LLM_INPUT/OUTPUT_PRICE_PER_MTOK. $0 for local models." />
        <Stat label="Model" value={view.model ? `${view.model}` : '-'} title={view.provider ?? undefined} />
        <Stat label="Regenerations" value={String(view.regenerations)} />
      </dl>
    </section>
  )
}
