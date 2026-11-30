import type { AskMode, AskRequest, RelevanceFilter, SearchMethod, TranslationStrategy } from '../types/api'

/** Everything the Playground form edits. Converted to an AskRequest by toAskRequest. */
export interface AskOptions {
  mode: AskMode
  method: SearchMethod
  strategy: TranslationStrategy
  topK: number
  rerank: string // '' = no reranking
  rerankTopN: number
  selfQuery: boolean
  expandParents: boolean
  window: number
  active: boolean
  activeRounds: number
  temperature: number
  maxAnswerTokens: number
  contextTokenBudget: number
  maxContextBlocks: number
  relevanceFilter: RelevanceFilter
  verifySupport: 'default' | 'on' | 'off'
  maxRegenerations: number
  maxCorrections: number
}

export const DEFAULT_ASK_OPTIONS: AskOptions = {
  mode: 'standard', method: 'hybrid', strategy: 'none', topK: 5, rerank: '', rerankTopN: 20,
  selfQuery: false, expandParents: true, window: 0, active: false, activeRounds: 2,
  temperature: 0.1, maxAnswerTokens: 500, contextTokenBudget: 2500, maxContextBlocks: 5,
  relevanceFilter: 'none', verifySupport: 'default', maxRegenerations: 1, maxCorrections: 2,
}

export const MODES: { value: AskMode; label: string; hint: string }[] = [
  { value: 'standard', label: 'Standard', hint: 'Retrieve, assemble context, answer with citations. One LLM call unless translation or grading is on.' },
  { value: 'self_rag', label: 'Self-RAG', hint: 'Decides whether to retrieve, grades passages, and checks that the answer is supported (LLM-judged). Slower.' },
  { value: 'crag', label: 'Corrective RAG', hint: 'Grades retrieval quality and retries with rewritten queries when evidence is weak. Searches only this knowledge base.' },
]

export const METHODS: { value: SearchMethod; label: string }[] = [
  { value: 'hybrid', label: 'Hybrid (dense + BM25, RRF)' },
  { value: 'dense', label: 'Dense (vectors)' },
  { value: 'sparse', label: 'Sparse (BM25)' },
]

export const STRATEGIES: { value: TranslationStrategy; label: string }[] = [
  { value: 'none', label: 'None (use the question as is)' },
  { value: 'auto', label: 'Auto (classify and route)' },
  { value: 'rewrite', label: 'Rewrite' },
  { value: 'expand', label: 'Expand' },
  { value: 'multi_query', label: 'Multi-query' },
  { value: 'decompose', label: 'Decompose' },
  { value: 'step_back', label: 'Step-back' },
  { value: 'hyde', label: 'HyDE (hypothetical answer)' },
]

type NumKey = { [K in keyof AskOptions]: AskOptions[K] extends number ? K : never }[keyof AskOptions]

/** Inclusive limits, mirroring the backend's Pydantic schema so errors show before the request. */
export const LIMITS: Record<NumKey, { min: number; max: number; label: string; integer: boolean }> = {
  topK: { min: 1, max: 50, label: 'Top K', integer: true },
  rerankTopN: { min: 1, max: 100, label: 'Rerank candidates', integer: true },
  window: { min: 0, max: 3, label: 'Neighbour window', integer: true },
  activeRounds: { min: 1, max: 4, label: 'Extra retrieval rounds', integer: true },
  temperature: { min: 0, max: 1, label: 'Temperature', integer: false },
  maxAnswerTokens: { min: 64, max: 2000, label: 'Max answer tokens', integer: true },
  contextTokenBudget: { min: 200, max: 16000, label: 'Context token budget', integer: true },
  maxContextBlocks: { min: 1, max: 12, label: 'Max context passages', integer: true },
  maxRegenerations: { min: 0, max: 2, label: 'Max regenerations', integer: true },
  maxCorrections: { min: 0, max: 3, label: 'Max corrections', integer: true },
}

export const MAX_QUERY_CHARS = 2000

export function validateAsk(query: string, o: AskOptions): string[] {
  const errors: string[] = []
  const q = query.trim()
  if (!q) errors.push('Enter a question.')
  else if (q.length > MAX_QUERY_CHARS) errors.push(`The question must be at most ${MAX_QUERY_CHARS} characters.`)
  for (const [key, lim] of Object.entries(LIMITS) as [NumKey, (typeof LIMITS)[NumKey]][]) {
    const v = o[key]
    if (!Number.isFinite(v) || v < lim.min || v > lim.max || (lim.integer && !Number.isInteger(v))) {
      errors.push(`${lim.label} must be ${lim.integer ? 'a whole number ' : ''}between ${lim.min} and ${lim.max}.`)
    }
  }
  return errors
}

export function toAskRequest(query: string, o: AskOptions): AskRequest {
  const topK = o.topK
  return {
    query: query.trim(),
    mode: o.mode,
    method: o.method,
    strategy: o.strategy,
    top_k: topK,
    candidate_k: Math.max(50, topK, o.rerank ? o.rerankTopN : 0),
    self_query: o.selfQuery,
    rerank: o.rerank || null,
    rerank_top_n: Math.max(o.rerankTopN, topK),
    contextual: { expand_parents: o.expandParents, window: o.window, dedupe: true },
    active: o.active ? { max_rounds: o.activeRounds, max_followups: 2, judge: 'llm' } : null,
    temperature: o.temperature,
    max_answer_tokens: o.maxAnswerTokens,
    context_token_budget: o.contextTokenBudget,
    max_context_blocks: o.maxContextBlocks,
    relevance_filter: o.relevanceFilter,
    verify_support: o.verifySupport === 'default' ? null : o.verifySupport === 'on',
    max_regenerations: o.maxRegenerations,
    max_corrections: o.maxCorrections,
  }
}

const STORAGE_KEY = 'rag.playground.options'

/** Allowed values for the enum-like options, so a stale saved value can't produce a 422. */
const CHOICES: Partial<Record<keyof AskOptions, readonly unknown[]>> = {
  mode: MODES.map((m) => m.value),
  method: METHODS.map((m) => m.value),
  strategy: STRATEGIES.map((s) => s.value),
  relevanceFilter: ['none', 'heuristic', 'llm'],
  verifySupport: ['default', 'on', 'off'],
}

/** Last-used options, merged over the defaults so new fields get sensible values. */
export function loadAskOptions(): AskOptions {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return DEFAULT_ASK_OPTIONS
    const saved = JSON.parse(raw) as Partial<AskOptions>
    const merged = { ...DEFAULT_ASK_OPTIONS }
    for (const k of Object.keys(DEFAULT_ASK_OPTIONS) as (keyof AskOptions)[]) {
      if (k in saved && typeof saved[k] === typeof DEFAULT_ASK_OPTIONS[k]) (merged as Record<string, unknown>)[k] = saved[k]
    }
    for (const [k, allowed] of Object.entries(CHOICES) as [keyof AskOptions, readonly unknown[]][]) {
      if (!allowed.includes(merged[k])) (merged as Record<string, unknown>)[k] = DEFAULT_ASK_OPTIONS[k]
    }
    return merged
  } catch {
    return DEFAULT_ASK_OPTIONS
  }
}

export function saveAskOptions(o: AskOptions): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(o))
  } catch {
    /* storage full or disabled: options just won't persist */
  }
}
