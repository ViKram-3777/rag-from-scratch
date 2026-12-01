import { Fragment } from 'react'
import { formatMs } from '../../lib/answer'
import { LAYOUT, loopCount, NODES, type NodeId, type NodeRun, type NodeSource } from '../../lib/pipeline'
import { Badge } from '../ui'

export const SOURCE_BADGE: Record<NodeSource | 'llm' | 'local', { label: string; tone: 'gray' | 'blue' | 'indigo' | 'amber' }> = {
  local: { label: 'local', tone: 'gray' },
  model: { label: 'model', tone: 'blue' },
  llm: { label: 'LLM', tone: 'indigo' },
  mixed: { label: 'LLM or local', tone: 'amber' },
  io: { label: 'I/O', tone: 'gray' },
}

const STATE_STYLE: Record<NodeRun['state'], string> = {
  idle: 'border-slate-300 bg-white dark:border-slate-700 dark:bg-slate-900',
  ran: 'border-indigo-400 bg-indigo-50/60 dark:border-indigo-700 dark:bg-indigo-950/40',
  skipped: 'border-dashed border-slate-300 bg-transparent opacity-60 dark:border-slate-700',
  error: 'border-red-400 bg-red-50 dark:border-red-800 dark:bg-red-950/40',
}

const STATE_LABEL: Record<NodeRun['state'], string> = { idle: '', ran: 'ran', skipped: 'skipped', error: 'error' }

function Arrow({ label }: { label?: string }) {
  return (
    <div className="flex flex-col items-center py-0.5 text-slate-400 dark:text-slate-600" aria-hidden="true">
      <span className="h-4 w-px bg-current" />
      {label && <span className="my-0.5 text-[10px] uppercase tracking-wide text-slate-500">{label}</span>}
      <span className="-mt-1 text-[10px] leading-none">▼</span>
    </div>
  )
}

function Node({ id, run, totalMs, selected, onSelect }: {
  id: NodeId; run: NodeRun; totalMs: number; selected: boolean; onSelect: (id: NodeId) => void
}) {
  const def = NODES[id]
  const src = SOURCE_BADGE[run.ranOn ?? def.source]
  const loops = loopCount(id, run)
  const state = STATE_LABEL[run.state]
  return (
    <div className="flex w-full max-w-[17rem] flex-col items-stretch">
      <button type="button" onClick={() => onSelect(id)} aria-pressed={selected} data-node={id} data-state={run.state}
        aria-label={`${def.label}${state ? `, ${state}` : ''}`}
        className={`rounded-lg border p-2.5 text-left transition hover:shadow-sm focus-visible:outline-2 focus-visible:outline-indigo-500 ${STATE_STYLE[run.state]} ${
          selected ? 'ring-2 ring-indigo-500 ring-offset-1 ring-offset-white dark:ring-offset-slate-950' : ''}`}>
        <div className="flex items-start justify-between gap-2">
          <span className="text-sm font-semibold leading-tight">{def.label}</span>
          <Badge tone={src.tone}>{src.label}</Badge>
        </div>
        {run.summary && <p className="mt-1 line-clamp-2 text-xs text-slate-600 dark:text-slate-300">{run.summary}</p>}
        {(run.ms !== null || run.count > 1 || run.state === 'error') && (
          <div className="mt-1.5 flex items-center gap-2 text-[11px] tabular-nums text-slate-500">
            {run.state === 'error' && <Badge tone="red">error</Badge>}
            {run.count > 1 && <span>×{run.count}</span>}
            {run.ms !== null && (
              <>
                <span className="h-1 flex-1 rounded bg-slate-200 dark:bg-slate-700">
                  <span className="block h-1 rounded bg-indigo-500" style={{ width: `${Math.min(100, Math.max(3, (run.ms / Math.max(totalMs, 1)) * 100))}%` }} />
                </span>
                <span>{formatMs(run.ms)}</span>
              </>
            )}
          </div>
        )}
      </button>
      {def.loop && (run.state !== 'skipped') && (
        <p className={`mt-1 text-center text-[11px] ${loops ? 'font-medium text-indigo-600 dark:text-indigo-400' : 'text-slate-500'}`}>
          ↺ {def.loop.label} → {NODES[def.loop.to].label}{loops ? ` (×${loops})` : ''}
        </p>
      )}
    </div>
  )
}

export function PipelineDiagram({ runs, totalMs = 0, selected, onSelect, hideSkipped = false }: {
  runs: Record<NodeId, NodeRun>
  totalMs?: number
  selected: NodeId | null
  onSelect: (id: NodeId) => void
  hideSkipped?: boolean
}) {
  const rows = LAYOUT.map((row) => ({
    ...row,
    nodes: hideSkipped ? row.nodes.filter((id) => runs[id].state !== 'skipped') : row.nodes,
  })).filter((row) => row.nodes.length > 0)

  return (
    <div className="@container" role="group" aria-label="Pipeline diagram">
      <div className="flex flex-col items-center">
        {rows.map((row, i) => (
          <Fragment key={row.id}>
            {i > 0 && <Arrow />}
            {row.kind && row.nodes.length > 1 ? (
              <div className={`w-full rounded-xl border border-dashed p-2 ${row.kind === 'parallel' ? 'border-indigo-200 dark:border-indigo-900' : 'border-slate-200 dark:border-slate-800'}`}>
                <p className="mb-1.5 text-center text-[11px] font-medium uppercase tracking-wide text-slate-500">
                  {row.kind === 'parallel' ? `${row.title} · in parallel, then fused`
                    : row.kind === 'branch' ? 'Self-RAG: retrieve, or answer directly'
                      : `${row.title} · optional, any combination`}
                </p>
                <div className={`grid justify-items-center gap-2 ${row.nodes.length === 3 ? '@xl:grid-cols-3' : '@md:grid-cols-2'}`}>
                  {row.nodes.map((id) => (
                    <Node key={id} id={id} run={runs[id]} totalMs={totalMs} selected={selected === id} onSelect={onSelect} />
                  ))}
                </div>
              </div>
            ) : (
              row.nodes.map((id) => (
                <Node key={id} id={id} run={runs[id]} totalMs={totalMs} selected={selected === id} onSelect={onSelect} />
              ))
            )}
          </Fragment>
        ))}
      </div>
    </div>
  )
}
