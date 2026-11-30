import { makeAskResponse, makeQueryDetail } from '../test/fixtures'
import { DEFAULT_ASK_OPTIONS, loadAskOptions, saveAskOptions, toAskRequest, validateAsk } from './askOptions'
import { buildPipeline, formatMs, fromAskResponse, fromQueryDetail, splitCitations, stageSource, statusInfo } from './answer'

describe('splitCitations', () => {
  it('separates text from [n] markers', () => {
    expect(splitCitations('A [1]. B [2][3]')).toEqual([
      { type: 'text', text: 'A ' }, { type: 'cite', marker: 1 }, { type: 'text', text: '. B ' },
      { type: 'cite', marker: 2 }, { type: 'cite', marker: 3 },
    ])
  })
  it('leaves text without markers alone', () => {
    expect(splitCitations('no cites [x]')).toEqual([{ type: 'text', text: 'no cites [x]' }])
    expect(splitCitations('')).toEqual([])
  })
})

describe('pipeline helpers', () => {
  it('nests retrieval sub-stages under the retrieval span', () => {
    const rows = buildPipeline(
      [{ stage: 'retrieval', ms: 5 }, { stage: 'generation', ms: 9 }],
      [{ stage: 'dense_retrieval', ms: 1 }, { stage: 'fusion', ms: 0.1 }],
    )
    expect(rows.map((r) => [r.span.stage, r.depth])).toEqual([
      ['retrieval', 0], ['dense_retrieval', 1], ['fusion', 1], ['generation', 0],
    ])
  })
  it('labels where each stage runs', () => {
    expect(stageSource({ stage: 'generation' })).toBe('llm')
    expect(stageSource({ stage: 'query_embedding' })).toBe('model')
    expect(stageSource({ stage: 'fusion' })).toBe('local')
    expect(stageSource({ stage: 'relevance_grading', source: 'heuristic' })).toBe('local')
    expect(stageSource({ stage: 'relevance_grading', source: 'llm' })).toBe('llm')
    expect(stageSource({ stage: 'sufficiency_judge', judge: 'llm' })).toBe('llm')
    expect(stageSource({ stage: 'corrective_retrieval' })).toBe('llm')
    expect(stageSource({ stage: 'retrieval', strategy: 'none' })).toBe('local')
    expect(stageSource({ stage: 'retrieval', strategy: 'hyde' })).toBe('llm')
  })
  it('formats durations and unknown statuses', () => {
    expect(formatMs(0.2)).toBe('<1 ms')
    expect(formatMs(412.4)).toBe('412 ms')
    expect(formatMs(1234)).toBe('1.23 s')
    expect(statusInfo('answered').tone).toBe('green')
    expect(statusInfo('something_new').label).toBe('something new')
  })
})

describe('answer view models', () => {
  it('builds a view from a live answer', () => {
    const v = fromAskResponse(makeAskResponse())
    expect(v.source).toBe('live')
    expect(v.blocks).toHaveLength(2)
    expect(v.pipeline.map((r) => r.span.stage)).toEqual(['retrieval', 'query_embedding', 'context_assembly', 'generation'])
    expect(v.model).toBe('llama3.2:3b')
  })
  it('builds a view from history and recovers the abstain reason from the trace', () => {
    const v = fromQueryDetail(makeQueryDetail({
      status: 'insufficient_context', abstained: true, citations: [],
      trace: [{ stage: 'retrieval', ms: 3 }, { stage: 'abstain', reason: 'no_retrieval_results' }],
    }))
    expect(v.source).toBe('history')
    expect(v.blocks).toBeNull()
    expect(v.abstainReason).toBe('no_retrieval_results')
  })
})

describe('ask options', () => {
  it('rejects an empty question and out-of-range numbers', () => {
    expect(validateAsk('   ', DEFAULT_ASK_OPTIONS)).toEqual(['Enter a question.'])
    const errs = validateAsk('q', { ...DEFAULT_ASK_OPTIONS, topK: 0, temperature: 2, maxContextBlocks: 2.5 })
    expect(errs).toHaveLength(3)
    expect(errs[0]).toMatch(/top k/i)
  })
  it('maps options to a request the backend accepts', () => {
    const r = toAskRequest('  hi  ', { ...DEFAULT_ASK_OPTIONS, topK: 8, rerank: 'bge-reranker-base', rerankTopN: 60, verifySupport: 'on', active: true })
    expect(r.query).toBe('hi')
    expect(r.rerank).toBe('bge-reranker-base')
    expect(r.candidate_k).toBe(60)
    expect(r.candidate_k).toBeGreaterThanOrEqual(r.top_k)
    expect(r.verify_support).toBe(true)
    expect(r.active).toMatchObject({ max_rounds: 2 })
    const plain = toAskRequest('hi', DEFAULT_ASK_OPTIONS)
    expect(plain.rerank).toBeNull()
    expect(plain.active).toBeNull()
    expect(plain.verify_support).toBeNull()
  })
  it('persists options and ignores corrupt or mistyped saved values', () => {
    saveAskOptions({ ...DEFAULT_ASK_OPTIONS, mode: 'crag', topK: 9 })
    expect(loadAskOptions()).toMatchObject({ mode: 'crag', topK: 9 })
    localStorage.setItem('rag.playground.options', JSON.stringify({ topK: 'many', mode: 'self_rag' }))
    expect(loadAskOptions()).toMatchObject({ topK: DEFAULT_ASK_OPTIONS.topK, mode: 'self_rag' })
    localStorage.setItem('rag.playground.options', '{not json')
    expect(loadAskOptions()).toEqual(DEFAULT_ASK_OPTIONS)
  })
})
