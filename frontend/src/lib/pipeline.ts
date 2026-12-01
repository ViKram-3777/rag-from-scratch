import type { AnswerStatus, TraceSpan } from '../types/api'
import { abstainReasonText, statusInfo } from './answer'

/** Where a stage runs. "mixed" = a local algorithm that may call the LLM, depending on options. */
export type NodeSource = 'local' | 'model' | 'llm' | 'mixed' | 'io'

export type NodeId =
  | 'question' | 'decision' | 'direct' | 'self_query' | 'routing' | 'translation' | 'embedding' | 'dense'
  | 'sparse' | 'fusion' | 'rerank' | 'context' | 'sufficiency' | 'grading' | 'corrective' | 'assembly'
  | 'generation' | 'verification' | 'outcome'

export interface NodeDef {
  id: NodeId
  label: string
  source: NodeSource
  /** Trace stage names that belong to this node. */
  stages: string[]
  description: string
  /** Shown when the node did not run in a given trace. */
  howToEnable?: string
  /** A loop drawn from this node back to an earlier one. */
  loop?: { to: NodeId; label: string }
}

const TRANSLATION_STAGES = ['rewrite', 'expand', 'multi_query', 'decompose', 'step_back', 'hyde']

export const NODES: Record<NodeId, NodeDef> = {
  question: { id: 'question', label: 'Question', source: 'io', stages: [], description: 'The user question, as typed.' },
  decision: {
    id: 'decision', label: 'Retrieval decision', source: 'llm', stages: ['retrieval_decision'],
    description: 'Self-RAG asks the LLM whether this message needs the documents at all (greetings and general chat do not).',
    howToEnable: 'Runs in Self-RAG mode.',
  },
  direct: {
    id: 'direct', label: 'Direct answer', source: 'llm', stages: ['direct_generation'],
    description: 'When Self-RAG decides no retrieval is needed, the LLM answers from general knowledge. Nothing is checked against your documents.',
    howToEnable: 'Only when Self-RAG decides retrieval is unnecessary.',
  },
  self_query: {
    id: 'self_query', label: 'Self-query filters', source: 'llm', stages: ['self_query'],
    description: 'The LLM splits the question into search text plus metadata filters (file type, author, dates), validated against this knowledge base.',
    howToEnable: 'Turn on "Self-query filters" in the Playground.',
  },
  routing: {
    id: 'routing', label: 'Classify and route', source: 'llm', stages: ['classify', 'routing'],
    description: 'Classifies the question (semantic, keyword, hybrid...) and picks dense, sparse or hybrid retrieval. Falls back to a local heuristic if the LLM fails.',
    howToEnable: 'Choose query translation "Auto".',
  },
  translation: {
    id: 'translation', label: 'Query translation', source: 'llm', stages: TRANSLATION_STAGES,
    description: 'Rewrites the question for search: rewrite, expansion, multi-query, decomposition into sub-questions, step-back, or HyDE (a hypothetical answer used as the dense query).',
    howToEnable: 'Pick a query translation strategy in the Playground.',
  },
  embedding: {
    id: 'embedding', label: 'Query embedding', source: 'model', stages: ['query_embedding'],
    description: "Turns each query variant into a vector with the knowledge base's embedding model.",
    howToEnable: 'Used by dense and hybrid retrieval.',
  },
  dense: {
    id: 'dense', label: 'Dense search', source: 'local', stages: ['dense_retrieval'],
    description: 'Nearest-neighbour search in pgvector (exact scan or HNSW), restricted to your own knowledge base in SQL.',
    howToEnable: 'Choose dense or hybrid retrieval.',
  },
  sparse: {
    id: 'sparse', label: 'BM25 search', source: 'local', stages: ['sparse_retrieval'],
    description: 'Keyword search with BM25 scoring, implemented in this project over its own term index.',
    howToEnable: 'Choose sparse or hybrid retrieval.',
  },
  fusion: {
    id: 'fusion', label: 'RRF fusion', source: 'local', stages: ['fusion', 'variant_fusion'],
    description: 'Reciprocal rank fusion merges ranked lists: dense with BM25, and the results of every query variant.',
    howToEnable: 'Runs for hybrid retrieval or when there are several query variants.',
  },
  rerank: {
    id: 'rerank', label: 'Rerank', source: 'model', stages: ['rerank'],
    description: 'A cross-encoder (or the local lexical scorer) rescores the top candidates against the original question.',
    howToEnable: 'Pick a reranker in the Playground.',
  },
  context: {
    id: 'context', label: 'Parent expansion and dedupe', source: 'local', stages: ['contextual_retrieval'],
    description: 'Swaps child chunks for their parents, adds neighbouring chunks if a window is set, and drops overlapping passages.',
  },
  sufficiency: {
    id: 'sufficiency', label: 'Sufficiency check', source: 'mixed', stages: ['sufficiency_judge'],
    description: 'Active retrieval: judges whether the passages answer the question. If not, it searches again with follow-up queries.',
    howToEnable: 'Turn on "Active retrieval" in the Playground.',
    loop: { to: 'embedding', label: 'follow-up search' },
  },
  grading: {
    id: 'grading', label: 'Relevance grading', source: 'mixed', stages: ['relevance_grading'],
    description: 'Labels each passage relevant, partial or irrelevant (LLM-judged, or a local heuristic) and drops irrelevant ones.',
    howToEnable: 'Runs in Self-RAG and CRAG, or with a relevance filter in Standard mode.',
  },
  corrective: {
    id: 'corrective', label: 'Corrective retrieval', source: 'llm', stages: ['corrective_retrieval'],
    description: 'CRAG: when the graded evidence is weak, it retries with a rewritten, step-back, then multi-query search, keeping only new passages.',
    howToEnable: 'Runs in Corrective RAG mode when retrieval quality is not "correct".',
    loop: { to: 'embedding', label: 'retry with a new query' },
  },
  assembly: {
    id: 'assembly', label: 'Context assembly', source: 'local', stages: ['context_assembly'],
    description: "Numbers the passages and fits them into the token budget, truncating or dropping what doesn't fit in the model's context window.",
  },
  generation: {
    id: 'generation', label: 'Generation', source: 'llm', stages: ['generation'],
    description: 'The LLM answers from the numbered passages only and must cite them like [1].',
  },
  verification: {
    id: 'verification', label: 'Citation and support check', source: 'mixed', stages: ['support_verification', 'regenerate'],
    description: 'Every citation must point to a passage that was in the context (local check). Optionally an LLM judge checks that the claims are supported. Failures trigger regeneration.',
    loop: { to: 'generation', label: 'regenerate' },
  },
  outcome: {
    id: 'outcome', label: 'Outcome', source: 'io', stages: ['abstain', 'withheld'],
    description: 'An answer with citations, or an explicit abstention ("insufficient evidence") or a withheld answer when the support check fails.',
  },
}

/** Rows of the diagram, top to bottom. Nodes in the same row run side by side or are alternatives. */
export const LAYOUT: { id: string; title?: string; nodes: NodeId[]; kind?: 'parallel' | 'branch' | 'group' }[] = [
  { id: 'in', nodes: ['question'] },
  { id: 'decide', nodes: ['decision', 'direct'], kind: 'branch' },
  { id: 'understand', title: 'Query construction', nodes: ['self_query', 'routing', 'translation'], kind: 'group' },
  { id: 'embed', nodes: ['embedding'] },
  { id: 'search', title: 'Retrieval', nodes: ['dense', 'sparse'], kind: 'parallel' },
  { id: 'fuse', nodes: ['fusion'] },
  { id: 'rerank', nodes: ['rerank'] },
  { id: 'context', nodes: ['context'] },
  { id: 'active', nodes: ['sufficiency'] },
  { id: 'grade', nodes: ['grading'] },
  { id: 'correct', nodes: ['corrective'] },
  { id: 'assemble', nodes: ['assembly'] },
  { id: 'generate', nodes: ['generation'] },
  { id: 'verify', nodes: ['verification'] },
  { id: 'out', nodes: ['outcome'] },
]

export type NodeState = 'idle' | 'ran' | 'skipped' | 'error'

export interface NodeRun {
  id: NodeId
  state: NodeState
  spans: TraceSpan[]
  /** Sum of the spans' durations, or null when none reported one. */
  ms: number | null
  /** Times this stage ran (variants, rounds, attempts). */
  count: number
  summary: string | null
  /** Where an LLM-or-local stage actually ran in this trace. */
  ranOn: 'llm' | 'local' | null
}

export interface RunInput {
  spans: TraceSpan[]
  status: AnswerStatus
  abstainReason: string | null
}

const n = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const plural = (k: number, word: string) =>
  `${k} ${k === 1 ? word : /[^aeiou]y$/.test(word) ? `${word.slice(0, -1)}ies` : `${word}s`}`

function summarize(id: NodeId, spans: TraceSpan[], run: RunInput): string | null {
  const last = spans[spans.length - 1]
  switch (id) {
    case 'question':
      return null
    case 'decision':
      return last ? (last.retrieve === false ? 'no retrieval needed' : 'retrieve') : null
    case 'routing': {
      const r = spans.find((s) => s.stage === 'routing')
      return r ? `${String(r.label)} → ${String(r.method)}` : null
    }
    case 'translation':
      return last ? `${last.stage.replace('_', '-')}${Array.isArray(last.output) ? `, ${plural(last.output.length, 'query')}` : ''}` : null
    case 'embedding':
      return last ? `${String(last.model ?? '')}${spans.length > 1 ? `, ${plural(spans.length, 'query')}` : ''}`.replace(/^, /, '') : null
    case 'dense':
    case 'sparse': {
      const c = spans.reduce((a, s) => a + (n(s.candidates) ?? 0), 0)
      const mode = id === 'dense' && typeof last?.search_mode === 'string' ? ` (${last.search_mode})` : ''
      return spans.length ? `${plural(c, 'candidate')}${mode}` : null
    }
    case 'fusion': {
      const f = spans.find((s) => s.stage === 'variant_fusion') ?? last
      return f ? `${plural(n(f.fused_candidates) ?? 0, 'candidate')}` : null
    }
    case 'rerank':
      return last ? (typeof last.error === 'string' ? 'failed, original order kept' : String(last.model ?? last.reranker ?? 'reranked')) : null
    case 'context':
      return last ? `${plural(n(last.blocks) ?? 0, 'passage')}` : null
    case 'sufficiency':
      return last ? `${last.sufficient ? 'sufficient' : 'insufficient'} after ${plural(spans.length, 'check')}` : null
    case 'grading': {
      const labels = spans.flatMap((s) => (Array.isArray(s.grades) ? (s.grades as { label: string }[]).map((g) => g.label) : []))
      if (!labels.length) return null
      const c = (l: string) => labels.filter((x) => x === l).length
      return `${c('relevant')} relevant, ${c('partial')} partial, ${c('irrelevant')} irrelevant`
    }
    case 'corrective':
      return last ? `${plural(spans.length, 'retry')}, quality ${String(last.quality_after)}` : null
    case 'assembly':
      return last ? `${plural(n(last.blocks) ?? 0, 'passage')}, ${n(last.used_tokens) ?? 0}/${n(last.budget_tokens) ?? 0} tokens` : null
    case 'generation':
      return spans.length ? plural(spans.length, 'attempt') : null
    case 'verification': {
      const v = [...spans].reverse().find((s) => s.stage === 'support_verification')
      const regen = spans.filter((s) => s.stage === 'regenerate').length
      const parts = [v ? String(v.level).replace(/_/g, ' ') : 'citations checked']
      if (regen) parts.push(plural(regen, 'regeneration'))
      return parts.join(', ')
    }
    case 'outcome':
      return statusInfo(run.status).label + (run.abstainReason ? `: ${abstainReasonText(run.abstainReason)}` : '')
    default:
      return null
  }
}

/** Match trace spans to diagram nodes. Without a run, every node is "idle" (architecture view). */
export function analyzeRun(run: RunInput | null, opts: { localRerankers?: string[] } = {}): Record<NodeId, NodeRun> {
  const out = {} as Record<NodeId, NodeRun>
  const ids = Object.keys(NODES) as NodeId[]
  for (const id of ids) {
    const def = NODES[id]
    const spans = run ? run.spans.filter((s) => def.stages.includes(s.stage)) : []
    const timed = spans.map((s) => n(s.ms)).filter((x): x is number => x !== null)
    let state: NodeState = !run ? 'idle' : spans.length ? 'ran' : 'skipped'
    if (run && spans.some((s) => typeof s.error === 'string')) state = 'error'
    let ranOn: NodeRun['ranOn'] = null
    if (def.source === 'mixed' && spans.length) {
      ranOn = spans.some((s) => s.source === 'llm' || s.judge === 'llm') ? 'llm' : 'local'
    }
    out[id] = {
      id, state, spans, ms: timed.length ? timed.reduce((a, b) => a + b, 0) : null, count: spans.length,
      summary: run ? summarize(id, spans, run) : null, ranOn,
    }
  }
  if (run) {
    out.question.state = 'ran'
    out.outcome.state = 'ran'
    // citations are always validated (locally) after a generation, even without the LLM support check
    if (out.generation.state === 'ran' && out.verification.state === 'skipped') {
      out.verification.state = 'ran'
      out.verification.ranOn = 'local'
    }
    // a reranker can be a local scorer (e.g. lexical overlap) rather than a cross-encoder model
    const local = opts.localRerankers ?? []
    if (out.rerank.state === 'ran' && out.rerank.spans.every((s) => local.includes(String(s.model)))) {
      out.rerank.ranOn = 'local'
    }
    if (out.verification.ranOn === null && out.verification.state === 'ran') {
      out.verification.ranOn = out.verification.spans.some((s) => s.source === 'llm') ? 'llm' : 'local'
    }
  }
  return out
}

/** Times the pipeline went round each loop in this run. */
export function loopCount(id: NodeId, r: NodeRun): number {
  if (id === 'sufficiency') return Math.max(0, r.count - 1)
  if (id === 'corrective') return r.count
  if (id === 'verification') return r.spans.filter((s) => s.stage === 'regenerate').length
  return 0
}
