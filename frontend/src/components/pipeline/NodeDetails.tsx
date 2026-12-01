import { formatMs, stageLabel } from '../../lib/answer'
import { NODES, type NodeId, type NodeRun } from '../../lib/pipeline'
import { SpanDetails } from '../playground/PipelineTrace'
import { Badge } from '../ui'
import { SOURCE_BADGE } from './PipelineDiagram'

export function NodeDetails({ id, run, hasRun }: { id: NodeId | null; run: NodeRun | null; hasRun: boolean }) {
  if (!id || !run) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Select a stage in the diagram to see what it does{hasRun ? ' and what it produced in this run' : ''}.
      </section>
    )
  }
  const def = NODES[id]
  const src = SOURCE_BADGE[def.source]
  return (
    <section aria-labelledby="node-heading" className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="node-heading" className="text-base font-semibold">{def.label}</h2>
        <Badge tone={src.tone}>{src.label}</Badge>
        {run.ranOn && run.ranOn !== def.source && <Badge tone={SOURCE_BADGE[run.ranOn].tone}>{run.ranOn === 'llm' ? 'LLM-judged here' : 'local here'}</Badge>}
      </div>
      <p className="text-sm text-slate-600 dark:text-slate-300">{def.description}</p>

      {hasRun && run.state === 'skipped' && (
        <p className="rounded-lg bg-slate-50 p-2.5 text-sm text-slate-600 dark:bg-slate-800/60 dark:text-slate-300">
          Not run for this question.{def.howToEnable ? ` ${def.howToEnable}` : ''}
        </p>
      )}
      {hasRun && run.state !== 'skipped' && (
        <dl className="grid grid-cols-2 gap-2 text-sm">
          <div><dt className="text-xs text-slate-500">Time</dt><dd className="font-medium tabular-nums">{run.ms !== null ? formatMs(run.ms) : '-'}</dd></div>
          <div><dt className="text-xs text-slate-500">Runs</dt><dd className="font-medium tabular-nums">{run.count || (run.state === 'ran' ? 1 : 0)}</dd></div>
          {run.summary && <div className="col-span-2"><dt className="text-xs text-slate-500">Result</dt><dd>{run.summary}</dd></div>}
        </dl>
      )}
      {!hasRun && def.howToEnable && <p className="text-xs text-slate-500">{def.howToEnable}</p>}

      {run.spans.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Trace data</h3>
          {run.spans.map((span, i) => (
            <div key={i}>
              {run.spans.length > 1 && (
                <p className="mb-1 text-xs font-medium text-slate-600 dark:text-slate-300">
                  {stageLabel(span.stage)}{typeof span.variant === 'string' ? ` · ${span.variant}` : ''}
                  {typeof span.ms === 'number' ? ` · ${formatMs(span.ms)}` : ''}
                </p>
              )}
              <SpanDetails span={span} className="max-h-72 overflow-y-auto" />
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
