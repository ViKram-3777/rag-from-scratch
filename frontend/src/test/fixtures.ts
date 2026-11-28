import type {
  AskResponse, DocumentItem, EmbeddingJob, EvalDataset, EvalQuestion, EvalResult, EvalRun, EvalRunDetail, KnowledgeBase, QueryDetail,
} from '../types/api'

export const makeDoc = (over: Partial<DocumentItem> = {}): DocumentItem => ({
  id: 1, kb_id: 1, filename: 'report.pdf', file_type: 'pdf', size_bytes: 2048, status: 'ready', error: null,
  doc_class: 'general', stats: { chunk_count: 4 }, created_at: '2026-01-01T00:00:00Z', meta: {},
  chunk_config: { strategy: 'recursive', chunk_size: 800, overlap: 100, parent_size: 2400 }, ...over,
})

export const makeJob = (over: Partial<EmbeddingJob> = {}): EmbeddingJob => ({
  id: 1, kb_id: 1, document_id: 1, model: 'hashing-bow', status: 'done', attempts: 1, error: null,
  chunks_total: 4, chunks_done: 4, chunks_new: 4, embed_ms: 1, wall_ms: 2,
  created_at: '2026-01-01T00:00:00Z', started_at: null, finished_at: null, ...over,
})

export const makeKb = (over: Partial<KnowledgeBase> = {}): KnowledgeBase => ({
  id: 1, name: 'Alpha', description: null, embedding_model: 'hashing-bow', created_at: '2026-01-01T00:00:00Z', ...over,
})
export const makeAskResponse = (over: Partial<AskResponse> = {}): AskResponse => ({
  question: 'What is RAG?', mode: 'standard', status: 'answered', answer: 'RAG retrieves passages [1].',
  abstained: false, abstain_reason: null, verified: false,
  citations: [{ marker: 1, document_id: 7, filename: 'rag.txt', chunk_ids: [70], start_char: 0, end_char: 40, snippet: 'Retrieval augmented generation fetches', truncated: false }],
  context: {
    blocks: [
      { marker: 1, document_id: 7, filename: 'rag.txt', start_char: 0, end_char: 40, chunk_ids: [70], truncated: false, estimated_tokens: 12, cited: true, relevance: null, content: 'Retrieval augmented generation fetches passages.' },
      { marker: 2, document_id: 8, filename: 'bread.txt', start_char: 0, end_char: 30, chunk_ids: [80], truncated: false, estimated_tokens: 9, cited: false, relevance: null, content: 'Sourdough bread needs a starter.' },
    ],
    budget: { budget_tokens: 2500, used_tokens: 21, blocks: [] },
  },
  verification: { citations: { valid_markers: [1], removed_invalid_markers: [], uncited_sentences: 0, weak_sentences: 0 }, support: null, regenerations: 0 },
  retrieval: {
    effective_query: 'What is RAG?', strategy: 'none', method: 'hybrid', filters_applied: {},
    variants: [{ name: 'original', query: 'What is RAG?', hits: 2 }], rerank: null, active: null,
    trace: [{ stage: 'query_embedding', ms: 20, model: 'hashing-bow' }],
    hits: [
      { chunk_id: 70, document_id: 7, filename: 'rag.txt', rank: 1, scores: { dense: 0.61, bm25: 2.4, rrf: 0.0328 } },
      { chunk_id: 80, document_id: 8, filename: 'bread.txt', rank: 2, scores: { dense: 0.1, rrf: 0.016 } },
    ],
  },
  retrieval_quality: null,
  usage: { provider: 'ollama', model: 'llama3.2:3b', llm_calls: 1, prompt_tokens: 300, completion_tokens: 30, estimated_cost_usd: 0 },
  latency_ms: 1500, warnings: [],
  trace: [{ stage: 'retrieval', ms: 40, hits: 2 }, { stage: 'context_assembly', ms: 0, blocks: 2 }, { stage: 'generation', ms: 1400, attempt: 1 }],
  query_id: 11, ...over,
})

export const makeQueryDetail = (over: Partial<QueryDetail> = {}): QueryDetail => ({
  id: 11, kb_id: 1, question: 'What is RAG?', mode: 'standard', status: 'answered', verified: false, abstained: false,
  latency_ms: 1500, llm_calls: 1, prompt_tokens: 300, completion_tokens: 30, estimated_cost: 0,
  created_at: '2026-01-02T00:00:00Z', config: {}, answer: 'RAG retrieves passages [1].', provider: 'ollama',
  model: 'llama3.2:3b', support_level: null, support_source: null, regenerations: 0,
  trace: [{ stage: 'retrieval', ms: 40 }, { stage: 'generation', ms: 1400 }],
  citations: [{ marker: 1, document_id: 7, filename: 'rag.txt', chunk_ids: [70], start_char: 0, end_char: 40, snippet: 'Retrieval augmented generation fetches' }],
  retrieval_results: [], ...over,
})

export const makeDataset = (over: Partial<EvalDataset> = {}): EvalDataset => ({
  id: 5, kb_id: 1, name: 'Golden set', description: null, question_count: 2, run_count: 0,
  created_at: '2026-01-01T00:00:00Z', ...over,
})

export const makeEvalQuestion = (over: Partial<EvalQuestion> = {}): EvalQuestion => ({
  id: 1, dataset_id: 5, question: 'How is bread made?', expected_answer: null,
  relevant_documents: [{ id: 2, filename: 'bread.txt', missing: false }], created_at: '2026-01-01T00:00:00Z', ...over,
})

export const makeRun = (over: Partial<EvalRun> = {}): EvalRun => ({
  id: 10, dataset_id: 5, kb_id: 1, name: 'Hybrid', config: { method: 'hybrid', top_k: 5, strategy: 'none', rerank: null },
  include_generation: false, status: 'done', error: null, total: 2, done: 2,
  metrics: {
    questions: 2, errors: 0, labelled: 2, hit_rate: 1, mrr: 0.75, ndcg: 0.8, recall: 1, precision: 0.4,
    mean_latency_ms: 12, llm_calls: 0, prompt_tokens: 0, completion_tokens: 0, estimated_cost_usd: 0,
  },
  created_at: '2026-01-01T00:00:00Z', started_at: null, finished_at: null, ...over,
})

export const makeResult = (over: Partial<EvalResult> = {}): EvalResult => ({
  id: 100, question_id: 1, position: 1, question: 'How is bread made?', expected_answer: null,
  relevant_document_ids: [2], retrieved: [{ document_id: 2, filename: 'bread.txt', rank: 1 }],
  retrieval_metrics: { hit_rate: 1, mrr: 1, ndcg: 1, recall: 1, precision: 1 },
  answer: null, answer_status: null, faithfulness: null, answer_relevancy: null, judge: null,
  latency_ms: 10, llm_calls: 0, prompt_tokens: 0, completion_tokens: 0, error: null, completed: true, ...over,
})

export const makeRunDetail = (over: Partial<EvalRunDetail> = {}): EvalRunDetail => ({ ...makeRun(), results: [makeResult()], ...over })
