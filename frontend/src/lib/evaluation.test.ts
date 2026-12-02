import { makeResult, makeRun, makeRunDetail } from '../test/fixtures'
import { bestValue, configSummary, metricsFor, parseImport, questionBreakdown, resultValue } from './evaluation'

describe('parseImport', () => {
  it('accepts an array or {questions}, strings, filenames and ids', () => {
    const out = parseImport(JSON.stringify({ questions: [
      'Plain question?', { question: ' Q2 ', relevant_filenames: ['a.txt'], relevant_document_ids: [3], expected_answer: 'x' },
    ] }))
    expect(out).toEqual({ questions: [
      { question: 'Plain question?' },
      { question: 'Q2', expected_answer: 'x', relevant_document_ids: [3], relevant_filenames: ['a.txt'] },
    ] })
    expect(parseImport('[{"question":"q","relevant_documents":["b.txt"]}]')).toMatchObject({ questions: [{ relevant_filenames: ['b.txt'] }] })
  })

  it('names the problem and the item', () => {
    expect(parseImport('{nope')).toEqual({ error: 'This is not valid JSON.' })
    expect(parseImport('[]')).toEqual({ error: 'The list is empty.' })
    expect(parseImport('{"q": 1}')).toMatchObject({ error: expect.stringMatching(/JSON array/) })
    expect(parseImport('["ok", {"question": ""}]')).toMatchObject({ error: expect.stringMatching(/^Item 2/) })
    expect(parseImport('[{"question":"q","relevant_document_ids":["1"]}]')).toMatchObject({ error: expect.stringMatching(/list of numbers/) })
    expect(parseImport(JSON.stringify(Array(501).fill('q')))).toMatchObject({ error: expect.stringMatching(/At most 500/) })
  })
})

describe('run comparison helpers', () => {
  it('picks the best run, but none when all tie; abstention is lower-is-better', () => {
    const a = makeRun({ id: 1 }), b = makeRun({ id: 2, metrics: { ...makeRun().metrics!, mrr: 0.5, abstention_rate: 0.1 } })
    const c = makeRun({ id: 3, metrics: { ...makeRun().metrics!, abstention_rate: 0.4 } })
    expect(bestValue([a, b], 'mrr')).toBe(0.75)
    expect(bestValue([a, b], 'hit_rate')).toBeNull()        // both 100%
    expect(bestValue([a], 'mrr')).toBeNull()                // nothing to compare against
    expect(bestValue([b, c], 'abstention_rate')).toBe(0.1)
  })

  it('matches questions across runs by id, then by text, and measures the spread', () => {
    const r1 = makeRunDetail({ id: 1, results: [
      makeResult({ question_id: 1, retrieval_metrics: { hit_rate: 1, mrr: 1, ndcg: 1, recall: 1, precision: 1 } }),
      makeResult({ id: 101, question_id: null, question: 'Deleted later', retrieval_metrics: null }),
    ] })
    const r2 = makeRunDetail({ id: 2, results: [
      makeResult({ id: 200, question_id: 1, retrieval_metrics: { hit_rate: 1, mrr: 0.5, ndcg: 0.6, recall: 1, precision: 0.5 } }),
      makeResult({ id: 201, question_id: 7, question: 'New question', error: 'provider down' }),
    ] })
    const rows = questionBreakdown([r1, r2], 'mrr')
    expect(rows.map((r) => r.question)).toEqual(['How is bread made?', 'Deleted later', 'New question'])
    expect(rows[0]).toMatchObject({ values: [1, 0.5], spread: 0.5 })
    expect(rows[2]).toMatchObject({ values: [null, null], errors: [null, 'provider down'], spread: null })
  })

  it('scores answers per question and lists generation metrics only when a run generated', () => {
    expect(resultValue(makeResult({ answer_status: 'insufficient_context' }), 'abstention_rate')).toBe(1)
    expect(resultValue(makeResult({ answer_status: 'answered', faithfulness: 0.5 }), 'faithfulness')).toBe(0.5)
    expect(resultValue(makeResult({ error: 'x' }), 'mrr')).toBeNull()
    expect(metricsFor([makeRun()])).not.toContain('faithfulness')
    expect(metricsFor([makeRun(), makeRun({ include_generation: true })])).toContain('faithfulness')
  })

  it('summarises a configuration in one line', () => {
    expect(configSummary({ method: 'sparse', top_k: 3 }, false)).toBe('sparse · top 3')
    expect(configSummary({ strategy: 'multi_query', rerank: 'lexical-overlap', mode: 'crag' }, true))
      .toBe('hybrid · top 5 · multi-query · rerank lexical-overlap · CRAG answers')
  })
})
