import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router-dom'
import { makeKb, makeQueryDetail } from '../test/fixtures'
import { mockFetch, renderWithProviders } from '../test/utils'
import PipelinePage from './PipelinePage'

const SAVED = makeQueryDetail({
  id: 3, question: 'How is bread made?',
  trace: [
    { stage: 'retrieval', ms: 40, hits: 2, stages: [
      { stage: 'query_embedding', ms: 20, model: 'bge-small' },
      { stage: 'dense_retrieval', ms: 5, candidates: 3, search_mode: 'exact' },
      { stage: 'sparse_retrieval', ms: 4, candidates: 2 },
      { stage: 'fusion', ms: 0.1, fused_candidates: 3 },
    ] },
    { stage: 'context_assembly', ms: 0, blocks: 2, used_tokens: 80, budget_tokens: 2500 },
    { stage: 'generation', ms: 1400, attempt: 1 },
  ],
})

const render = (route: string) =>
  renderWithProviders(
    <Routes><Route path="/knowledge-bases/:kbId/pipeline" element={<PipelinePage />} /></Routes>,
    { route },
  )

function backend() {
  return mockFetch((url) => {
    if (url === '/api/knowledge-bases/1') return { body: makeKb() }
    if (url.startsWith('/api/knowledge-bases/1/queries')) return { body: [SAVED] }
    if (url === '/api/queries/3') return { body: SAVED }
    if (url === '/api/rerank-models') return { body: [] }
    return undefined
  })
}

const node = (name: RegExp) => within(screen.getByRole('group', { name: 'Pipeline diagram' })).getByRole('button', { name })

describe('PipelinePage', () => {
  it('shows the architecture when no question is selected', async () => {
    backend()
    const user = userEvent.setup()
    render('/knowledge-bases/1/pipeline')
    expect(await screen.findByRole('heading', { name: 'Architecture' })).toBeInTheDocument()
    expect(node(/^RRF fusion$/)).toHaveAttribute('data-state', 'idle')
    await user.click(node(/^Rerank$/))
    expect(screen.getByRole('heading', { name: 'Rerank' })).toBeInTheDocument()
    expect(screen.getByText(/pick a reranker in the playground/i)).toBeInTheDocument()
  })

  it('replays a saved question: ran and skipped stages, with trace data', async () => {
    backend()
    const user = userEvent.setup()
    render('/knowledge-bases/1/pipeline?q=3')
    expect(await screen.findByText('“How is bread made?”')).toBeInTheDocument()
    expect(node(/^Dense search, ran$/)).toBeInTheDocument()
    expect(node(/^BM25 search, ran$/)).toBeInTheDocument()
    expect(node(/^Rerank, skipped$/)).toBeInTheDocument()
    expect(node(/^Citation and support check, ran$/)).toBeInTheDocument()

    await user.click(node(/^Dense search/))
    const details = screen.getByRole('region', { name: 'Dense search' })
    expect(within(details).getByText('search_mode')).toBeInTheDocument()
    expect(within(details).getByText('3 candidates (exact)')).toBeInTheDocument()

    await user.click(node(/^Rerank/))
    expect(screen.getByText(/not run for this question/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Hide skipped stages' }))
    expect(within(screen.getByRole('group', { name: 'Pipeline diagram' })).queryByRole('button', { name: /^Rerank/ })).toBeNull()
  })

  it('opens a question from the history list', async () => {
    backend()
    const user = userEvent.setup()
    render('/knowledge-bases/1/pipeline')
    await user.click(await screen.findByText('How is bread made?'))
    expect(await screen.findByRole('heading', { name: 'This run' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /open in playground/i })).toHaveAttribute('href', '/knowledge-bases/1/playground?q=3')
  })
})
