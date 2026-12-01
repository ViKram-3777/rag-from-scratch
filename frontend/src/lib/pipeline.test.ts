import { storedPipeline } from './answer'
import { analyzeRun, LAYOUT, loopCount, NODES } from './pipeline'

const spans = [
  { stage: 'multi_query', ms: 900, output: ['a', 'b'] },
  { stage: 'query_embedding', ms: 20, model: 'bge-small', variant: 'original' },
  { stage: 'dense_retrieval', ms: 10, candidates: 3, search_mode: 'exact', variant: 'original' },
  { stage: 'sparse_retrieval', ms: 8, candidates: 2, variant: 'original' },
  { stage: 'dense_retrieval', ms: 12, candidates: 4, search_mode: 'exact', variant: 'multi_query_1' },
  { stage: 'fusion', ms: 0.1, fused_candidates: 3 },
  { stage: 'variant_fusion', fused_candidates: 5 },
  { stage: 'rerank', model: 'lexical-overlap', ms: 2 },
  { stage: 'relevance_grading', ms: 5, source: 'heuristic', grades: [{ label: 'relevant' }, { label: 'irrelevant' }] },
  { stage: 'context_assembly', ms: 0, blocks: 2, used_tokens: 90, budget_tokens: 2500 },
  { stage: 'generation', ms: 4000, attempt: 1 },
  { stage: 'regenerate', reasons: ['cite'] },
  { stage: 'generation', ms: 3000, attempt: 2 },
]

describe('analyzeRun', () => {
  it('marks every node idle without a run (architecture view)', () => {
    const runs = analyzeRun(null)
    expect(Object.values(runs).every((r) => r.state === 'idle')).toBe(true)
  })

  it('matches spans to nodes and summarises them', () => {
    const runs = analyzeRun({ spans, status: 'answered', abstainReason: null })
    expect(runs.translation).toMatchObject({ state: 'ran', summary: 'multi-query, 2 queries' })
    expect(runs.dense).toMatchObject({ state: 'ran', count: 2, ms: 22, summary: '7 candidates (exact)' })
    expect(runs.fusion.summary).toBe('5 candidates') // the cross-variant fusion is the final one
    expect(runs.rerank).toMatchObject({ summary: 'lexical-overlap', ranOn: null })
    expect(analyzeRun({ spans, status: 'answered', abstainReason: null }, { localRerankers: ['lexical-overlap'] }).rerank.ranOn).toBe('local')
    expect(runs.grading).toMatchObject({ ranOn: 'local', summary: '1 relevant, 0 partial, 1 irrelevant' })
    expect(runs.generation).toMatchObject({ count: 2, ms: 7000, summary: '2 attempts' })
    expect(runs.verification).toMatchObject({ state: 'ran', ranOn: 'local', summary: 'citations checked, 1 regeneration' })
    expect(loopCount('verification', runs.verification)).toBe(1)
    expect(runs.decision.state).toBe('skipped')
    expect(runs.corrective.state).toBe('skipped')
    expect(runs.outcome.summary).toBe('Answered')
  })

  it('flags errors and explains abstentions', () => {
    const runs = analyzeRun({
      spans: [{ stage: 'rerank', error: 'model download failed' }, { stage: 'abstain', reason: 'no_retrieval_results' }],
      status: 'insufficient_context', abstainReason: 'no_retrieval_results',
    })
    expect(runs.rerank.state).toBe('error')
    expect(runs.rerank.summary).toMatch(/original order kept/)
    expect(runs.outcome.summary).toBe('Insufficient evidence: No passages matched the question.')
    expect(runs.verification.state).toBe('skipped') // no generation happened
  })

  it('counts active-retrieval rounds and CRAG retries', () => {
    const runs = analyzeRun({
      spans: [
        { stage: 'sufficiency_judge', judge: 'llm', sufficient: false },
        { stage: 'sufficiency_judge', judge: 'llm', sufficient: true },
        { stage: 'corrective_retrieval', quality_after: 'ambiguous' },
        { stage: 'corrective_retrieval', quality_after: 'correct' },
      ],
      status: 'answered', abstainReason: null,
    })
    expect(runs.sufficiency).toMatchObject({ ranOn: 'llm', summary: 'sufficient after 2 checks' })
    expect(loopCount('sufficiency', runs.sufficiency)).toBe(1)
    expect(runs.corrective.summary).toBe('2 retries, quality correct')
    expect(loopCount('corrective', runs.corrective)).toBe(2)
  })

  it('places every node in the layout exactly once', () => {
    const placed = LAYOUT.flatMap((r) => r.nodes)
    expect(new Set(placed).size).toBe(placed.length)
    expect([...placed].sort()).toEqual(Object.keys(NODES).sort())
  })
})

describe('storedPipeline', () => {
  it('unnests saved retrieval sub-stages and drops the raw "stages" key', () => {
    const rows = storedPipeline([
      { stage: 'retrieval', ms: 30, stages: [{ stage: 'dense_retrieval', ms: 5 }] },
      { stage: 'generation', ms: 100 },
    ])
    expect(rows.map((r) => [r.span.stage, r.depth])).toEqual([['retrieval', 0], ['dense_retrieval', 1], ['generation', 0]])
    expect('stages' in rows[0].span).toBe(false)
  })
  it('handles entries saved before sub-stages were kept', () => {
    expect(storedPipeline([{ stage: 'retrieval', ms: 3 }]).map((r) => r.span.stage)).toEqual(['retrieval'])
  })
})
