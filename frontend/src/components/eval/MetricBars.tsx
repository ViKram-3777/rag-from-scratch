import { useState } from 'react'
import { formatPct, type MetricDef } from '../../lib/evaluation'
import { Badge } from '../ui'

export interface BarRow { id: number; name: string; value: number | null; note?: string }

const GRID = [0, 0.25, 0.5, 0.75, 1]
const TICK_LABELS = [0, 0.5, 1]   // fewer labels than gridlines so they never collide in a narrow panel

/**
 * One metric, one bar per run, on a shared 0–100% axis. Bars use one hue (#257de0, dark #338ced; validated):
 * runs are identified by their row label, never by colour. Bars are ≤16px with a 4px rounded data end.
 */
export function MetricBars({ metric, rows, best }: { metric: MetricDef; rows: BarRow[]; best: number | null }) {
  const [hover, setHover] = useState<number | null>(null)
  const titleId = `metric-${metric.key}`
  return (
    <figure className="@container rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900" aria-labelledby={titleId}>
      <figcaption className="mb-3">
        <div className="flex flex-wrap items-center gap-2">
          <h3 id={titleId} className="text-sm font-semibold">{metric.label}</h3>
          {metric.kind === 'llm' && <Badge tone="amber">LLM-judged</Badge>}
          {!metric.higherIsBetter && <span className="text-xs text-slate-500">lower is better</span>}
        </div>
        <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{metric.description}</p>
      </figcaption>

      <div className="grid grid-cols-[minmax(0,7.5rem)_1fr] gap-x-3 @sm:grid-cols-[minmax(0,10rem)_1fr]">
        {rows.map((r) => {
          const isBest = r.value != null && best != null && r.value === best
          const label = `${r.name}: ${r.value == null ? 'not measured' : formatPct(r.value)}${isBest ? ' (best)' : ''}`
          return (
            <div key={r.id} className="contents">
              <div className={`flex min-w-0 items-center gap-1 py-1 text-xs ${isBest ? 'font-semibold' : 'text-slate-600 dark:text-slate-300'}`}>
                <span className="truncate" title={r.name}>{r.name}</span>
                {isBest && <span className="shrink-0 text-[10px] font-medium uppercase tracking-wide text-slate-500">best</span>}
              </div>
              <div className="relative py-1 pr-14" tabIndex={0} aria-label={label}
                onPointerEnter={() => setHover(r.id)} onPointerLeave={() => setHover(null)}
                onFocus={() => setHover(r.id)} onBlur={() => setHover(null)}>
                <div className="relative h-4">
                  {GRID.map((t) => (
                    <span key={t} aria-hidden className="absolute -top-1 -bottom-1 w-px bg-slate-200 dark:bg-slate-700/70" style={{ left: `${t * 100}%` }} />
                  ))}
                  {r.value == null ? (
                    <span className="absolute left-1 top-0 text-xs leading-4 text-slate-400">{r.note ?? 'not measured'}</span>
                  ) : (
                    <>
                      <div aria-hidden className={`absolute left-0 top-0 h-4 rounded-r bg-[#257de0] transition-opacity dark:bg-[#338ced] ${hover === r.id ? 'opacity-75' : ''}`}
                        style={{ width: `max(${r.value * 100}%, 2px)` }} />
                      <span aria-hidden className="absolute top-0 text-xs font-medium leading-4 tabular-nums text-slate-800 dark:text-slate-100"
                        style={{ left: `calc(${r.value * 100}% + 6px)` }}>{formatPct(r.value, 0)}</span>
                    </>
                  )}
                  {hover === r.id && (
                    <div role="tooltip" className="pointer-events-none absolute bottom-full z-10 mb-2 -translate-x-1/2 whitespace-nowrap rounded-md border border-slate-200 bg-white px-2 py-1 text-xs shadow-md dark:border-slate-700 dark:bg-slate-800"
                      style={{ left: `${Math.min(Math.max((r.value ?? 0) * 100, 15), 85)}%` }}>
                      <span className="flex items-center gap-1.5">
                        <span aria-hidden className="inline-block h-0.5 w-3 rounded bg-[#257de0] dark:bg-[#338ced]" />
                        <strong className="tabular-nums">{r.value == null ? '–' : formatPct(r.value)}</strong>
                        {isBest && <span className="text-slate-500">best</span>}
                      </span>
                      <span className="block text-slate-500 dark:text-slate-400">{r.name}</span>
                      {r.note && r.value != null && <span className="block text-slate-500 dark:text-slate-400">{r.note}</span>}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )
        })}
        <div />
        <div className="relative mt-1 h-4 pr-14 text-[10px] tabular-nums text-slate-400" aria-hidden>
          <div className="relative h-full">
            {TICK_LABELS.map((t) => (
              <span key={t} className={`absolute top-0 ${t === 0 ? '' : t === 1 ? '-translate-x-full' : '-translate-x-1/2'}`} style={{ left: `${t * 100}%` }}>
                {t * 100}%
              </span>
            ))}
          </div>
        </div>
      </div>
    </figure>
  )
}
