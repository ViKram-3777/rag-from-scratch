import type {
  AnswerStatus, AskMode, AskResponse, CitationItem, ContextBlock, QueryDetail, RetrievalHit, TraceSpan,
} from '../types/api'

export type Segment = { type: 'text'; text: string } | { type: 'cite'; marker: number }

/** Split an answer into plain text and [n] citation markers (the backend normalises [1, 2] to [1][2]). */
export function splitCitations(answer: string): Segment[] {
  const out: Segment[] = []
  const re = /\[(\d{1,3})\]/g
  let last = 0
  for (let m = re.exec(answer); m; m = re.exec(answer)) {
    if (m.index > last) out.push({ type: 'text', text: answer.slice(last, m.index) })
    out.push({ type: 'cite', marker: Number(m[1]) })
    last = m.index + m[0].length
  }
  if (last < answer.length) out.push({ type: 'text', text: answer.slice(last) })
  return out
}

type Tone = 'gray' | 'blue' | 'green' | 'red' | 'indigo' | 'amber'

const STATUS: Record<string, { label: string; tone: Tone; hint: string }> = {
  answered: { label: 'Answered', tone: 'green', hint: 'Generated from the retrieved passages, with citations checked against them.' },
  answered_without_retrieval: {
    label: 'Answered without retrieval', tone: 'amber',
    hint: 'Self-RAG decided no retrieval was needed. The answer comes from the model alone and was not checked against your documents.',
  },
  insufficient_context: { label: 'Insufficient evidence', tone: 'amber', hint: 'The pipeline abstained because the documents did not support an answer.' },
  withheld_unsupported: { label: 'Withheld', tone: 'red', hint: 'A draft was produced but the support check found it unsupported, so it was withheld.' },
}

export function statusInfo(status: AnswerStatus): { label: string; tone: Tone; hint: string } {
  return STATUS[status] ?? { label: status.replace(/_/g, ' '), tone: 'gray', hint: '' }
}

export const MODE_LABELS: Record<AskMode, string> = { standard: 'Standard', self_rag: 'Self-RAG', crag: 'CRAG' }

const ABSTAIN_REASONS: Record<string, string> = {
  no_retrieval_results: 'No passages matched the question.',
  no_relevant_context: 'Passages were found, but the grader judged none of them relevant.',
  retrieval_incorrect: 'Retrieval quality was judged incorrect.',
  retrieval_incorrect_after_corrections: 'Retrieval quality stayed poor after corrective retrieval.',
  context_does_not_fit_budget: 'No passage fit in the context token budget.',
  model_reported_insufficient_context: 'The model reported that the passages do not contain the answer.',
  empty_generation: 'The model returned an empty answer.',
  unsupported_by_context: 'The answer was not supported by the passages.',
}
export const abstainReasonText = (r: string | null | undefined): string | null =>
  r ? (ABSTAIN_REASONS[r] ?? r.replace(/_/g, ' ')) : null

/** One row of the pipeline view. Retrieval sub-stages are nested under the "retrieval" span. */
export interface PipelineRow { span: TraceSpan; depth: number }

export function buildPipeline(trace: TraceSpan[], retrievalTrace: TraceSpan[] = []): PipelineRow[] {
  const rows: PipelineRow[] = []
  let nested = false
  for (const span of trace) {
    rows.push({ span, depth: 0 })
    if (span.stage === 'retrieval' && !nested) {
      nested = true
      for (const sub of retrievalTrace) rows.push({ span: sub, depth: 1 })
    }
  }
  return rows
}

export const STAGE_LABELS: Record<string, string> = {
  retrieval_decision: 'Retrieval decision',
  direct_generation: 'Direct generation',
  retrieval: 'Retrieval',
  rewrite: 'Query rewrite',
  expand: 'Query expansion',
  multi_query: 'Multi-query',
  decompose: 'Decomposition',
  step_back: 'Step-back query',
  hyde: 'HyDE',
  classify: 'Query classification',
  routing: 'Routing',
  self_query: 'Self-query filters',
  sufficiency_judge: 'Sufficiency check',
  query_embedding: 'Query embedding',
  dense_retrieval: 'Dense search',
  sparse_retrieval: 'BM25 search',
  fusion: 'RRF fusion',
  variant_fusion: 'Fusion across variants',
  rerank: 'Rerank',
  contextual_retrieval: 'Parent expansion and dedupe',
  active_retrieval: 'Active retrieval',
  relevance_grading: 'Relevance grading',
  corrective_retrieval: 'Corrective retrieval',
  context_assembly: 'Context assembly',
  generation: 'Generation',
  support_verification: 'Support verification',
  regenerate: 'Regenerate',
  abstain: 'Abstain',
  withheld: 'Withheld',
}
export const stageLabel = (s: string): string => STAGE_LABELS[s] ?? s.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())

/** Stages that call an external model, labelled so the trace shows what is local and what is not. */
const EXTERNAL_STAGES = new Set([
  'retrieval_decision', 'direct_generation', 'rewrite', 'expand', 'multi_query', 'decompose', 'step_back', 'hyde',
  'classify', 'self_query', 'generation', 'support_verification', 'corrective_retrieval',
])
export function stageSource(span: TraceSpan): 'llm' | 'model' | 'local' {
  if (span.stage === 'query_embedding' || span.stage === 'rerank') return 'model'
  if (span.stage === 'relevance_grading' || span.stage === 'support_verification') return span.source === 'llm' ? 'llm' : 'local'
  if (span.stage === 'sufficiency_judge') return span.judge === 'llm' ? 'llm' : 'local'
  // top-level retrieval uses the LLM when a translation strategy ran (its sub-stages show which)
  if (span.stage === 'retrieval') return typeof span.strategy === 'string' && span.strategy !== 'none' ? 'llm' : 'local'
  return EXTERNAL_STAGES.has(span.stage) ? 'llm' : 'local'
}

/** What the result view needs, built either from a live answer or from a saved history entry. */
export interface AnswerView {
  source: 'live' | 'history'
  queryId: number | null
  question: string
  mode: AskMode
  status: AnswerStatus
  answer: string
  abstainReason: string | null
  verified: boolean
  citations: CitationItem[]
  blocks: ContextBlock[] | null
  hits: RetrievalHit[] | null
  warnings: string[]
  provider: string | null
  model: string | null
  llmCalls: number
  promptTokens: number
  completionTokens: number
  costUsd: number
  tokensEstimated: boolean
  latencyMs: number
  supportLevel: string | null
  supportSource: string | null
  unsupportedClaims: string[]
  regenerations: number
  effectiveQuery: string | null
  variants: { name: string; query: string; hits: number }[]
  correction: AskResponse['retrieval_quality']
  pipeline: PipelineRow[]
  createdAt: string | null
}

export function fromAskResponse(r: AskResponse): AnswerView {
  const support = r.verification?.support ?? null
  return {
    source: 'live', queryId: r.query_id ?? null, question: r.question, mode: r.mode, status: r.status,
    answer: r.answer, abstainReason: r.abstain_reason, verified: r.verified, citations: r.citations,
    blocks: r.context?.blocks ?? null, hits: r.retrieval?.hits ?? null, warnings: r.warnings,
    provider: r.usage.provider, model: r.usage.model, llmCalls: r.usage.llm_calls,
    promptTokens: r.usage.prompt_tokens, completionTokens: r.usage.completion_tokens,
    costUsd: r.usage.estimated_cost_usd, tokensEstimated: Boolean(r.usage.token_counts_estimated),
    latencyMs: r.latency_ms, supportLevel: support?.level ?? null, supportSource: support?.source ?? null,
    unsupportedClaims: support?.unsupported_claims ?? [], regenerations: r.verification?.regenerations ?? 0,
    effectiveQuery: r.retrieval?.effective_query ?? null, variants: r.retrieval?.variants ?? [],
    correction: r.retrieval_quality, pipeline: buildPipeline(r.trace, r.retrieval?.trace ?? []), createdAt: null,
  }
}

/** Saved traces nest the retrieval sub-stages under the retrieval span as "stages" (older entries don't). */
export function storedPipeline(trace: TraceSpan[]): PipelineRow[] {
  let sub: TraceSpan[] = []
  const top = trace.map((span) => {
    if (span.stage !== 'retrieval' || !('stages' in span)) return span
    const { stages, ...rest } = span
    if (Array.isArray(stages) && sub.length === 0) sub = stages as TraceSpan[]
    return rest as TraceSpan
  })
  return buildPipeline(top, sub)
}

/** History stores the answer, citations and trace, but not passages, scores or warnings. */
export function fromQueryDetail(d: QueryDetail): AnswerView {
  const abstain = d.trace.find((s) => s.stage === 'abstain')
  return {
    source: 'history', queryId: d.id, question: d.question, mode: d.mode, status: d.status,
    answer: d.answer ?? '', abstainReason: typeof abstain?.reason === 'string' ? abstain.reason : null,
    verified: d.verified, citations: d.citations, blocks: null, hits: null, warnings: [],
    provider: d.provider, model: d.model, llmCalls: d.llm_calls, promptTokens: d.prompt_tokens,
    completionTokens: d.completion_tokens, costUsd: d.estimated_cost, tokensEstimated: false,
    latencyMs: d.latency_ms, supportLevel: d.support_level, supportSource: d.support_source, unsupportedClaims: [],
    regenerations: d.regenerations, effectiveQuery: null, variants: [], correction: null,
    pipeline: storedPipeline(d.trace), createdAt: d.created_at,
  }
}

export function formatMs(ms: number): string {
  if (!Number.isFinite(ms)) return '-'
  if (ms < 1) return '<1 ms'
  if (ms < 1000) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`
}

export function formatCost(usd: number): string {
  if (!usd) return '$0'
  return usd < 0.01 ? `$${usd.toFixed(5)}` : `$${usd.toFixed(3)}`
}
