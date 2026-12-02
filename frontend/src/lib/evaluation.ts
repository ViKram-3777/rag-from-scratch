import type { AskRequest, EvalQuestionIn, EvalResult, EvalRun, EvalRunDetail, RunMetrics } from '../types/api'
import { toAskRequest, type AskOptions } from './askOptions'

export type MetricKey = 'hit_rate' | 'mrr' | 'ndcg' | 'recall' | 'precision' | 'faithfulness' | 'answer_relevancy' | 'abstention_rate'

export interface MetricDef {
  key: MetricKey
  label: string
  short: string
  description: string
  /** retrieval = computed locally from labels; llm = an LLM judge's opinion; rate = a share of questions */
  kind: 'retrieval' | 'llm' | 'rate'
  higherIsBetter: boolean
}

export const METRICS: MetricDef[] = [
  { key: 'hit_rate', label: 'Hit rate', short: 'Hit', kind: 'retrieval', higherIsBetter: true,
    description: 'Share of questions where at least one relevant document was retrieved.' },
  { key: 'mrr', label: 'MRR', short: 'MRR', kind: 'retrieval', higherIsBetter: true,
    description: 'Mean reciprocal rank: 1 if the first relevant document is ranked first, 1/2 if second, and so on.' },
  { key: 'ndcg', label: 'nDCG', short: 'nDCG', kind: 'retrieval', higherIsBetter: true,
    description: 'Rewards ranking all relevant documents near the top (1 = the best ordering possible).' },
  { key: 'recall', label: 'Recall', short: 'Recall', kind: 'retrieval', higherIsBetter: true,
    description: 'Share of the relevant documents that were retrieved.' },
  { key: 'precision', label: 'Precision', short: 'Prec.', kind: 'retrieval', higherIsBetter: true,
    description: 'Share of the retrieved documents that are relevant.' },
  { key: 'faithfulness', label: 'Faithfulness', short: 'Faith.', kind: 'llm', higherIsBetter: true,
    description: "Share of the answer's claims that the retrieved passages support. LLM-judged." },
  { key: 'answer_relevancy', label: 'Answer relevancy', short: 'Relev.', kind: 'llm', higherIsBetter: true,
    description: 'How directly the answer addresses the question (judge rating 1–5 scaled to 0–100%). LLM-judged.' },
  { key: 'abstention_rate', label: 'Abstention rate', short: 'Abst.', kind: 'rate', higherIsBetter: false,
    description: 'Share of questions answered with "insufficient evidence" instead of an answer.' },
]
export const RETRIEVAL_KEYS: MetricKey[] = ['hit_rate', 'mrr', 'ndcg', 'recall', 'precision']
export const GENERATION_KEYS: MetricKey[] = ['faithfulness', 'answer_relevancy', 'abstention_rate']
export const metricDef = (k: MetricKey): MetricDef => METRICS.find((m) => m.key === k)!

export function metricValue(m: RunMetrics | null | undefined, k: MetricKey): number | null {
  const v = m?.[k]
  return typeof v === 'number' ? v : null
}

export const formatPct = (v: number | null | undefined, digits = 1): string =>
  v == null ? '–' : `${(v * 100).toFixed(digits)}%`

/** The best value of a metric among runs; null when fewer than two runs have it or they all score the same. */
export function bestValue(runs: EvalRun[], k: MetricKey): number | null {
  const vals = runs.map((r) => metricValue(r.metrics, k)).filter((v): v is number => v != null)
  if (vals.length < 2 || new Set(vals).size === 1) return null
  return metricDef(k).higherIsBetter ? Math.max(...vals) : Math.min(...vals)
}

const STRATEGY_NAMES: Record<string, string> = {
  auto: 'auto-routing', rewrite: 'rewrite', expand: 'expansion', multi_query: 'multi-query', decompose: 'decomposition',
  step_back: 'step-back', hyde: 'HyDE',
}
const MODE_NAMES: Record<string, string> = { standard: 'Standard', self_rag: 'Self-RAG', crag: 'CRAG' }

/** One line describing a run's configuration, e.g. "hybrid · top 5 · multi-query · rerank lexical-overlap". */
export function configSummary(c: Partial<AskRequest>, includeGeneration: boolean): string {
  const parts = [c.method ?? 'hybrid', `top ${c.top_k ?? 5}`]
  if (c.strategy && c.strategy !== 'none') parts.push(STRATEGY_NAMES[c.strategy] ?? c.strategy)
  if (c.rerank) parts.push(`rerank ${c.rerank}`)
  if (c.self_query) parts.push('self-query')
  if (c.active) parts.push('active retrieval')
  if (includeGeneration) parts.push(`${MODE_NAMES[c.mode ?? 'standard'] ?? c.mode} answers`)
  return parts.join(' · ')
}

export interface Preset { id: string; label: string; description: string; config: Partial<AskRequest> }

/** Retrieval configurations for a one-click strategy comparison. All are local (no LLM) except multi-query. */
export const PRESETS: Preset[] = [
  { id: 'dense', label: 'Dense', description: 'Vector search only.', config: { method: 'dense' } },
  { id: 'sparse', label: 'BM25', description: 'Keyword search only.', config: { method: 'sparse' } },
  { id: 'hybrid', label: 'Hybrid', description: 'Dense + BM25 fused with RRF.', config: { method: 'hybrid' } },
  { id: 'hybrid_rerank', label: 'Hybrid + rerank', description: 'Hybrid, then the local lexical reranker.',
    config: { method: 'hybrid', rerank: 'lexical-overlap', rerank_top_n: 20 } },
  { id: 'hybrid_multi', label: 'Hybrid + multi-query', description: 'Hybrid over LLM-generated query variants (uses the LLM).',
    config: { method: 'hybrid', strategy: 'multi_query' } },
]

/** A run config from the Playground's options (minus the question). */
export function configFromAskOptions(o: AskOptions): Partial<AskRequest> {
  const { query: _q, ...rest } = toAskRequest('placeholder', o)
  void _q
  return rest
}

export const MAX_IMPORT = 500

/** Parse pasted JSON: an array of questions or {"questions": [...]}. Returns questions or an error message. */
export function parseImport(text: string): { questions: EvalQuestionIn[] } | { error: string } {
  let data: unknown
  try {
    data = JSON.parse(text)
  } catch {
    return { error: 'This is not valid JSON.' }
  }
  const list = Array.isArray(data) ? data : (data && typeof data === 'object' && Array.isArray((data as { questions?: unknown }).questions))
    ? (data as { questions: unknown[] }).questions : null
  if (!list) return { error: 'Expected a JSON array of questions, or an object with a "questions" array.' }
  if (list.length === 0) return { error: 'The list is empty.' }
  if (list.length > MAX_IMPORT) return { error: `At most ${MAX_IMPORT} questions can be imported at once.` }
  const out: EvalQuestionIn[] = []
  for (const [i, item] of list.entries()) {
    const n = i + 1
    if (typeof item === 'string') { out.push({ question: item }); continue }
    if (!item || typeof item !== 'object') return { error: `Item ${n} must be an object or a string.` }
    const o = item as Record<string, unknown>
    if (typeof o.question !== 'string' || !o.question.trim()) return { error: `Item ${n} needs a "question" string.` }
    const ids = o.relevant_document_ids ?? []
    const names = o.relevant_filenames ?? o.relevant_documents ?? []
    if (!Array.isArray(ids) || !ids.every((x) => Number.isInteger(x))) return { error: `Item ${n}: "relevant_document_ids" must be a list of numbers.` }
    if (!Array.isArray(names) || !names.every((x) => typeof x === 'string')) return { error: `Item ${n}: "relevant_filenames" must be a list of file names.` }
    if (o.expected_answer != null && typeof o.expected_answer !== 'string') return { error: `Item ${n}: "expected_answer" must be text.` }
    out.push({
      question: o.question.trim(), expected_answer: (o.expected_answer as string | undefined) ?? null,
      relevant_document_ids: ids as number[], relevant_filenames: names as string[],
    })
  }
  return { questions: out }
}

export const IMPORT_EXAMPLE = `[
  { "question": "How does Postgres decide to use an index?",
    "relevant_filenames": ["postgres.txt"],
    "expected_answer": "When the planner expects few rows." },
  { "question": "What does sourdough need?", "relevant_filenames": ["bread.txt"] }
]`

const ANSWERED = new Set(['answered', 'answered_without_retrieval'])

/** One question's score on a metric (null when not measured: unlabelled, retrieval-only, error...). */
export function resultValue(r: EvalResult, k: MetricKey): number | null {
  if (r.error) return null
  if (k === 'faithfulness') return r.faithfulness
  if (k === 'answer_relevancy') return r.answer_relevancy
  if (k === 'abstention_rate') return r.answer_status == null ? null : ANSWERED.has(r.answer_status) ? 0 : 1
  return r.retrieval_metrics?.[k] ?? null
}

export interface BreakdownRow { key: string; question: string; values: (number | null)[]; errors: (string | null)[]; spread: number | null }

/** Questions across runs, matched by question id (or text, for questions deleted since), in dataset order. */
export function questionBreakdown(runs: EvalRunDetail[], k: MetricKey): BreakdownRow[] {
  const rows = new Map<string, BreakdownRow>()
  runs.forEach((run, i) => {
    for (const r of run.results) {
      const key = r.question_id != null ? `id:${r.question_id}` : `text:${r.question}`
      let row = rows.get(key)
      if (!row) {
        row = { key, question: r.question, values: runs.map(() => null), errors: runs.map(() => null), spread: null }
        rows.set(key, row)
      }
      row.values[i] = resultValue(r, k)
      row.errors[i] = r.error
    }
  })
  for (const row of rows.values()) {
    const vals = row.values.filter((v): v is number => v != null)
    row.spread = vals.length >= 2 ? Math.max(...vals) - Math.min(...vals) : null
  }
  return [...rows.values()]
}

/** Metrics worth showing for a set of runs: retrieval always, generation only if some run generated answers. */
export function metricsFor(runs: Pick<EvalRun, 'include_generation'>[]): MetricKey[] {
  return runs.some((r) => r.include_generation) ? [...RETRIEVAL_KEYS, ...GENERATION_KEYS] : RETRIEVAL_KEYS
}

export function formatCost(usd: number | null | undefined): string {
  if (usd == null) return '–'
  if (usd === 0) return '$0'
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(2)}`
}
