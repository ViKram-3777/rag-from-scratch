export interface User { id: number; email: string; role: string }
export interface TokenResponse { access_token: string; token_type: string }

export type Strategy = 'fixed' | 'recursive' | 'sentence' | 'semantic' | 'parent_child'
export interface ChunkConfig { strategy: Strategy; chunk_size: number; overlap: number; parent_size: number }

export interface KnowledgeBase {
  id: number; name: string; description: string | null; embedding_model: string; created_at: string
}
export interface NewKnowledgeBase { name: string; description?: string | null; embedding_model?: string }

export type DocStatus = 'pending' | 'processing' | 'ready' | 'failed'
export interface DocumentStats { chunk_count?: number; char_count?: number }
export interface DocumentItem {
  id: number; kb_id: number; filename: string; file_type: string; size_bytes: number
  status: DocStatus; error: string | null; doc_class: string | null
  chunk_config: ChunkConfig; stats: DocumentStats | null; created_at: string
  meta: Record<string, string>
}
export interface Chunk {
  id: number; chunk_index: number; level: 'flat' | 'parent' | 'child'
  parent_chunk_id: number | null; content: string; start_char: number; end_char: number
}

export type JobStatus = 'queued' | 'running' | 'done' | 'failed'
export interface EmbeddingJob {
  id: number; kb_id: number; document_id: number; model: string; status: JobStatus; attempts: number
  error: string | null; chunks_total: number; chunks_done: number; chunks_new: number
  embed_ms: number; wall_ms: number; created_at: string; started_at: string | null; finished_at: string | null
}

export interface ModelInfo { name: string; provider: string; dim: number; metric: string; hf_id: string | null; description: string }
export interface ModelStats {
  model: string; provider: string; dim: number; metric: string; embedded_chunks: number
  vector_bytes: number; embed_ms_total: number; vectors_computed: number
  ms_per_vector: number | null; index_bytes_all_kbs: number | null
}
export interface IndexStats { knowledge_base_id: number; default_model: string; models: ModelStats[] }
// ---- Phase 8b: ask / playground / history ----
export type AskMode = 'standard' | 'self_rag' | 'crag'
export type SearchMethod = 'dense' | 'sparse' | 'hybrid'
export type TranslationStrategy =
  | 'none' | 'auto' | 'rewrite' | 'expand' | 'multi_query' | 'decompose' | 'step_back' | 'hyde'
export type RelevanceFilter = 'none' | 'heuristic' | 'llm'

export interface AskRequest {
  query: string
  mode: AskMode
  method: SearchMethod
  strategy: TranslationStrategy
  top_k: number
  candidate_k: number
  self_query: boolean
  rerank: string | null
  rerank_top_n: number
  contextual: { expand_parents: boolean; window: number; dedupe: boolean }
  active: { max_rounds: number; max_followups: number; judge: 'llm' | 'heuristic' } | null
  temperature: number
  max_answer_tokens: number
  context_token_budget: number
  max_context_blocks: number
  relevance_filter: RelevanceFilter
  verify_support: boolean | null
  max_regenerations: number
  max_corrections: number
}

export type AnswerStatus =
  | 'answered' | 'answered_without_retrieval' | 'insufficient_context' | 'withheld_unsupported' | (string & {})

/** One stage of the pipeline. Extra keys vary by stage and are shown as details. */
export interface TraceSpan { stage: string; ms?: number; [key: string]: unknown }

export interface CitationItem {
  marker: number; document_id: number | null; filename: string; chunk_ids: number[]
  start_char: number; end_char: number; snippet: string; truncated?: boolean
}

export interface ContextBlock {
  marker: number; document_id: number; filename: string; start_char: number; end_char: number
  chunk_ids: number[]; truncated: boolean; estimated_tokens: number; cited: boolean
  relevance: 'relevant' | 'partial' | 'irrelevant' | null; content: string
}

export interface BudgetInfo {
  budget_tokens: number; used_tokens: number
  blocks: { filename: string; document_id: number; estimated_tokens: number; action: string }[]
}

export interface RetrievalHit {
  chunk_id: number; document_id: number; filename: string; rank: number; scores: Record<string, number>
}

export interface SupportResult {
  level: 'supported' | 'partially_supported' | 'not_supported' | (string & {})
  source: 'llm' | 'heuristic' | (string & {}); unsupported_claims: string[]; warning?: string
}

export interface Usage {
  provider: string; model: string; llm_calls: number; prompt_tokens: number; completion_tokens: number
  estimated_cost_usd: number; token_counts_estimated?: boolean
  calls?: { task: string; prompt_tokens: number; completion_tokens: number; ms: number; tokens_estimated?: boolean }[]
}

export interface AskResponse {
  question: string; mode: AskMode; status: AnswerStatus; answer: string; abstained: boolean
  abstain_reason: string | null; verified: boolean; citations: CitationItem[]
  context: { blocks: ContextBlock[] | null; budget: BudgetInfo | null } | null
  verification: {
    citations: { valid_markers: number[]; removed_invalid_markers: number[]; uncited_sentences: number; weak_sentences: number }
    support: SupportResult | null; regenerations: number
  } | null
  retrieval: {
    effective_query: string; strategy: string; method: string; filters_applied: Record<string, unknown>
    variants: { name: string; query: string; hits: number }[]; rerank: Record<string, unknown> | null
    active: Record<string, unknown> | null; trace: TraceSpan[]; hits: RetrievalHit[]
  } | null
  retrieval_quality: {
    initial: string; final: string
    corrections: { action: string; effective_query: string; new_blocks: number; quality_after: string }[]
  } | null
  usage: Usage; latency_ms: number; warnings: string[]; trace: TraceSpan[]; query_id: number
}

export interface QuerySummary {
  id: number; kb_id: number; question: string; mode: AskMode; status: AnswerStatus; verified: boolean
  abstained: boolean; latency_ms: number; llm_calls: number; prompt_tokens: number; completion_tokens: number
  estimated_cost: number; created_at: string
}

export interface QueryDetail extends QuerySummary {
  config: Partial<AskRequest>; answer: string | null; provider: string | null; model: string | null
  support_level: string | null; support_source: string | null; regenerations: number; trace: TraceSpan[]
  citations: CitationItem[]
  retrieval_results: { stage: string; rank: number; chunk_id: number | null; document_id: number | null; score: number | null }[]
}

export interface RerankModel { name: string; provider: string; hf_id: string | null; description: string }

// ---- Phase 9: evaluation ----
export interface EvalDataset {
  id: number; kb_id: number; name: string; description: string | null
  question_count: number; run_count: number; created_at: string
}
export interface EvalQuestion {
  id: number; dataset_id: number; question: string; expected_answer: string | null
  relevant_documents: { id: number; filename: string | null; missing: boolean }[]; created_at: string
}
export interface EvalQuestionIn {
  question: string; expected_answer?: string | null; relevant_document_ids?: number[]; relevant_filenames?: string[]
}
export type RunStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
export interface RunMetrics {
  questions: number; errors: number; labelled: number
  hit_rate: number | null; mrr: number | null; ndcg: number | null; recall: number | null; precision: number | null
  mean_latency_ms: number | null; llm_calls: number; prompt_tokens: number; completion_tokens: number
  estimated_cost_usd: number
  faithfulness?: number | null; answer_relevancy?: number | null; abstention_rate?: number | null; judged?: number
}
export interface EvalRun {
  id: number; dataset_id: number; kb_id: number; name: string; config: Partial<AskRequest>
  include_generation: boolean; status: RunStatus; error: string | null; total: number; done: number
  metrics: RunMetrics | null; created_at: string; started_at: string | null; finished_at: string | null
}
export interface EvalResult {
  id: number; question_id: number | null; position: number; question: string; expected_answer: string | null
  relevant_document_ids: number[]; retrieved: { document_id: number; filename: string; rank: number }[]
  retrieval_metrics: { hit_rate: number; mrr: number; ndcg: number; recall: number; precision: number } | null
  answer: string | null; answer_status: AnswerStatus | null; faithfulness: number | null; answer_relevancy: number | null
  judge: { source?: string; warnings?: string[]; claims?: { claim: string; supported: boolean; verbatim?: boolean }[]
    relevancy_rating?: number; relevancy_reason?: string } | null
  latency_ms: number; llm_calls: number; prompt_tokens: number; completion_tokens: number
  error: string | null; completed: boolean
}
export interface EvalRunDetail extends EvalRun { results: EvalResult[] }
export interface NewEvalRun { name?: string; include_generation: boolean; config: Partial<AskRequest> }
