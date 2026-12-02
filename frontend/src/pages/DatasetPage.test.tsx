import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router-dom'
import { makeDataset, makeDoc, makeEvalQuestion, makeKb, makeResult, makeRun, makeRunDetail } from '../test/fixtures'
import { mockFetch, renderWithProviders } from '../test/utils'
import DatasetPage from './DatasetPage'
import EvaluationPage from './EvaluationPage'
import type { EvalRun } from '../types/api'

const DOCS = [makeDoc({ id: 2, filename: 'bread.txt' }), makeDoc({ id: 3, filename: 'postgres.txt' })]
const QUESTIONS = [
  makeEvalQuestion(),
  makeEvalQuestion({ id: 2, question: 'Which index?', relevant_documents: [{ id: 9, filename: null, missing: true }] }),
]
const HYBRID = makeRun()
const BM25 = makeRun({ id: 11, name: 'BM25', config: { method: 'sparse', top_k: 5 },
  metrics: { ...makeRun().metrics!, mrr: 0.5, ndcg: 0.6 } })
const ANSWERS = makeRun({ id: 12, name: 'With answers', include_generation: true,
  metrics: { ...makeRun().metrics!, faithfulness: 0.5, answer_relevancy: 1, abstention_rate: 0.5, judged: 1, llm_calls: 6 } })

function backend(runs: EvalRun[] = [HYBRID, BM25], over: (url: string, init: RequestInit) => ReturnType<Parameters<typeof mockFetch>[0]> = () => undefined) {
  return mockFetch((url, init) => {
    const custom = over(url, init)
    if (custom) return custom
    if (url === '/api/knowledge-bases/1') return { body: makeKb() }
    if (url === '/api/knowledge-bases/1/documents') return { body: DOCS }
    if (url === '/api/knowledge-bases/1/eval-datasets') return { body: [makeDataset({ question_count: 2, run_count: runs.length })] }
    if (url === '/api/eval-datasets/5') return { body: makeDataset({ run_count: runs.length }) }
    if (url === '/api/eval-datasets/5/questions') return { body: QUESTIONS }
    if (url === '/api/eval-datasets/5/runs' && !init.method) return { body: runs }
    if (url === '/api/rerank-models') return { body: [{ name: 'lexical-overlap', provider: 'local', hf_id: null, description: '' }] }
    if (url === '/api/eval-runs/10') return { body: makeRunDetail() }
    if (url === '/api/eval-runs/11') return { body: makeRunDetail({ ...BM25, results: [
      makeResult({ id: 300, retrieved: [{ document_id: 3, filename: 'postgres.txt', rank: 1 }, { document_id: 2, filename: 'bread.txt', rank: 2 }],
        retrieval_metrics: { hit_rate: 1, mrr: 0.5, ndcg: 0.63, recall: 1, precision: 0.5 } }),
    ] }) }
    if (url === '/api/eval-runs/12') return { body: makeRunDetail({ ...ANSWERS, results: [
      makeResult({ id: 400, retrieved: [{ document_id: 3, filename: 'postgres.txt', rank: 1 }], relevant_document_ids: [2],
        retrieval_metrics: { hit_rate: 0, mrr: 0, ndcg: 0, recall: 0, precision: 0 },
        answer: 'Bake it in a hot oven.', answer_status: 'answered', faithfulness: 0.5, answer_relevancy: 1,
        judge: { source: 'llm', claims: [{ claim: 'Bread is baked', supported: true }, { claim: 'At 900 degrees', supported: false }],
          relevancy_rating: 5, relevancy_reason: 'direct', warnings: [] } }),
    ] }) }
    return undefined
  })
}

const render = (route: string) =>
  renderWithProviders(
    <Routes>
      <Route path="/knowledge-bases/:kbId/evaluation" element={<EvaluationPage />} />
      <Route path="/knowledge-bases/:kbId/evaluation/:datasetId" element={<DatasetPage />} />
    </Routes>,
    { route },
  )

const bodyOf = (fetchMock: ReturnType<typeof mockFetch>, url: string, method = 'POST') =>
  fetchMock.mock.calls.filter(([u, i]) => String(u) === url && (i as RequestInit | undefined)?.method === method)
    .map(([, i]) => JSON.parse(String((i as RequestInit).body)))

describe('EvaluationPage', () => {
  it('lists datasets and creates one', async () => {
    const fetchMock = backend([], (url, init) =>
      url === '/api/knowledge-bases/1/eval-datasets' && init.method === 'POST' ? { status: 201, body: makeDataset({ id: 5 }) } : undefined)
    const user = userEvent.setup()
    render('/knowledge-bases/1/evaluation')
    expect(await screen.findByRole('link', { name: 'Golden set' })).toHaveAttribute('href', '/knowledge-bases/1/evaluation/5')
    await user.click(screen.getAllByRole('button', { name: 'New dataset' })[0])
    await user.click(screen.getByRole('button', { name: 'Create' }))
    expect(screen.getByText('Enter a name.')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Name'), '  Smoke set ')
    await user.click(screen.getByRole('button', { name: 'Create' }))
    expect(await screen.findByRole('heading', { name: 'Golden set' })).toBeInTheDocument()   // navigated to the dataset
    expect(bodyOf(fetchMock, '/api/knowledge-bases/1/eval-datasets')).toEqual([{ name: 'Smoke set', description: null }])
  })
})

describe('DatasetPage', () => {
  it('shows questions, flags deleted documents, and adds a labelled question', async () => {
    const fetchMock = backend([], (url, init) =>
      url === '/api/eval-datasets/5/questions' && init.method === 'POST' ? { status: 201, body: makeEvalQuestion({ id: 3 }) } : undefined)
    const user = userEvent.setup()
    render('/knowledge-bases/1/evaluation/5?tab=questions')
    expect(await screen.findByText('Which index?')).toBeInTheDocument()
    expect(screen.getByText('deleted #9')).toBeInTheDocument()
    expect(screen.getByText(/point at documents that were deleted/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Add question' }))
    const dialog = screen.getByRole('dialog')
    await user.type(within(dialog).getByLabelText('Question'), 'What is a btree?')
    await user.click(await within(dialog).findByRole('checkbox', { name: 'postgres.txt' }))
    await user.click(within(dialog).getByRole('button', { name: 'Add question' }))
    await screen.findByRole('button', { name: 'Import JSON' })
    expect(bodyOf(fetchMock, '/api/eval-datasets/5/questions')).toEqual([
      { question: 'What is a btree?', expected_answer: null, relevant_document_ids: [3] },
    ])
  })

  it('validates pasted JSON before importing', async () => {
    const fetchMock = backend([], (url, init) =>
      url === '/api/eval-datasets/5/questions/import' && init.method === 'POST' ? { status: 201, body: { imported: 1 } } : undefined)
    const user = userEvent.setup()
    render('/knowledge-bases/1/evaluation/5?tab=questions')
    await user.click(await screen.findByRole('button', { name: 'Import JSON' }))
    const box = screen.getByLabelText('JSON')
    await user.type(box, 'not json')
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(screen.getByText('This is not valid JSON.')).toBeInTheDocument()
    expect(bodyOf(fetchMock, '/api/eval-datasets/5/questions/import')).toEqual([])
    await user.clear(box)
    await user.click(box)
    await user.paste('[{"question": "Sourdough?", "relevant_filenames": ["bread.txt"]}]')
    await user.click(screen.getByRole('button', { name: 'Import' }))
    await screen.findByRole('button', { name: 'Add question' })
    expect(bodyOf(fetchMock, '/api/eval-datasets/5/questions/import')).toEqual([
      { questions: [{ question: 'Sourdough?', expected_answer: null, relevant_document_ids: [], relevant_filenames: ['bread.txt'] }] },
    ])
  })

  it('starts one run per ticked strategy preset', async () => {
    let next = 20
    const fetchMock = backend([HYBRID], (url, init) =>
      url === '/api/eval-datasets/5/runs' && init.method === 'POST' ? { status: 202, body: makeRun({ id: next++, status: 'queued' }) } : undefined)
    const user = userEvent.setup()
    render('/knowledge-bases/1/evaluation/5?tab=runs')
    await user.click(await screen.findByRole('button', { name: 'New run' }))
    await user.click(screen.getByRole('checkbox', { name: /^Dense/ }))          // untick two of the four defaults
    await user.click(screen.getByRole('checkbox', { name: /^Hybrid \+ rerank/ }))
    await user.click(screen.getByRole('checkbox', { name: /also generate and judge answers/i }))
    expect(screen.getByText(/at least 3 LLM calls per question/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Start 2 runs' }))
    await screen.findByRole('button', { name: 'New run' })
    expect(bodyOf(fetchMock, '/api/eval-datasets/5/runs')).toEqual([
      { name: 'BM25 + answers', include_generation: true, config: { method: 'sparse' } },
      { name: 'Hybrid + answers', include_generation: true, config: { method: 'hybrid' } },
    ])
  })

  it('shows progress and lets a running run be cancelled', async () => {
    const running = makeRun({ id: 13, name: 'Slow run', status: 'running', done: 1, total: 4, metrics: null })
    const fetchMock = backend([running], (url, init) =>
      url === '/api/eval-runs/13/cancel' && init.method === 'POST' ? { body: { ...running, status: 'cancelled' } } : undefined)
    const user = userEvent.setup()
    render('/knowledge-bases/1/evaluation/5?tab=runs')
    expect(await screen.findByRole('progressbar', { name: 'Slow run progress' })).toHaveAttribute('aria-valuenow', '1')
    expect(screen.getByRole('checkbox', { name: 'Select Slow run for comparison' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(fetchMock.mock.calls.some(([u]) => String(u) === '/api/eval-runs/13/cancel')).toBe(true)
  })

  it('compares runs: one panel per metric, best marked, table view and per-question differences', async () => {
    backend([HYBRID, BM25])
    const user = userEvent.setup()
    render('/knowledge-bases/1/evaluation/5?tab=compare&compare=10,11')
    const mrr = await screen.findByRole('figure', { name: 'MRR' })
    expect(within(mrr).getByLabelText('Hybrid: 75.0% (best)')).toBeInTheDocument()
    expect(within(mrr).getByLabelText('BM25: 50.0%')).toBeInTheDocument()
    // a tie marks nobody
    expect(within(screen.getByRole('figure', { name: 'Hit rate' })).queryByText('best')).not.toBeInTheDocument()
    expect(screen.queryByRole('figure', { name: 'Faithfulness' })).not.toBeInTheDocument()   // retrieval-only runs
    const table = screen.getByRole('table', { name: 'Metrics by run' })
    expect(within(table).getByRole('row', { name: /^MRR/ })).toHaveTextContent('75.0% (best)50.0%')
    const perQuestion = screen.getByRole('table', { name: 'MRR per question and run' })
    expect(within(perQuestion).getByRole('row', { name: /How is bread made/ })).toHaveTextContent('100%50%')
    // removing a run below two hides the comparison
    await user.click(screen.getByRole('checkbox', { name: /BM25/ }))
    expect(screen.getByText('Pick at least two runs to compare.')).toBeInTheDocument()
  })

  it('labels LLM-judged metrics and shows a run’s per-question detail', async () => {
    backend([ANSWERS, HYBRID])
    const user = userEvent.setup()
    render('/knowledge-bases/1/evaluation/5?tab=runs&run=12')
    expect(await screen.findByRole('heading', { name: 'With answers' })).toBeInTheDocument()
    expect(screen.getByText('Faithfulness').parentElement).toHaveTextContent('Faithfulness50.0%LLM-judged')
    await user.click(screen.getByRole('radio', { name: 'Misses (1)' }))
    await user.click(screen.getByRole('button', { name: /How is bread made/ }))
    expect(screen.getByText('Missed: bread.txt')).toBeInTheDocument()
    expect(screen.getByText('Bake it in a hot oven.')).toBeInTheDocument()
    expect(screen.getByText('Not supported:', { exact: false }).parentElement).toHaveTextContent('At 900 degrees')
    expect(screen.getByText(/rated 5\/5: direct/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '← All runs' }))
    expect(await screen.findByRole('button', { name: 'New run' })).toBeInTheDocument()
  })
})
