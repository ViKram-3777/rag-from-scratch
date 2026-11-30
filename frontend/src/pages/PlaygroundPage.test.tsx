import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router-dom'
import type { AskRequest } from '../types/api'
import { makeAskResponse, makeKb, makeQueryDetail } from '../test/fixtures'
import { mockFetch, renderWithProviders } from '../test/utils'
import PlaygroundPage from './PlaygroundPage'

const RERANKERS = [{ name: 'lexical-overlap', provider: 'local', hf_id: null, description: 'Word overlap' }]
const HISTORY = [{ ...makeQueryDetail({ id: 3, question: 'Earlier question?' }) }]

const render = (route = '/knowledge-bases/1/playground') =>
  renderWithProviders(
    <Routes><Route path="/knowledge-bases/:kbId/playground" element={<PlaygroundPage />} /></Routes>,
    { route },
  )

function backend(overrides: (url: string, init: RequestInit) => { status?: number; body?: unknown } | undefined = () => undefined) {
  return mockFetch((url, init) => {
    const o = overrides(url, init)
    if (o) return o
    if (url === '/api/knowledge-bases/1') return { body: makeKb() }
    if (url === '/api/rerank-models') return { body: RERANKERS }
    if (url.startsWith('/api/knowledge-bases/1/queries')) return { body: HISTORY }
    if (url === '/api/queries/3') return { body: makeQueryDetail({ id: 3, question: 'Earlier question?', answer: 'Saved answer [1].' }) }
    if (url === '/api/knowledge-bases/1/ask') return { body: makeAskResponse() }
    return undefined
  })
}

describe('PlaygroundPage', () => {
  it('asks a question, shows the cited answer, passages and trace', async () => {
    const f = backend()
    const user = userEvent.setup()
    render()
    await user.type(await screen.findByLabelText('Question'), 'What is RAG?')
    await user.selectOptions(screen.getByLabelText('Mode'), 'crag')
    await user.click(screen.getByRole('button', { name: 'Ask' }))

    expect(await screen.findByTestId('answer-text')).toHaveTextContent('RAG retrieves passages')
    const call = f.mock.calls.find((c) => c[0] === '/api/knowledge-bases/1/ask')!
    const body = JSON.parse(String(call[1]!.body)) as AskRequest
    expect(body).toMatchObject({ query: 'What is RAG?', mode: 'crag', method: 'hybrid', rerank: null })

    // the citation marker highlights its passage
    await user.click(screen.getByRole('button', { name: 'Show source 1' }))
    expect(screen.getByRole('button', { name: 'Show source 1' })).toHaveAttribute('aria-pressed', 'true')
    expect(document.getElementById('passage-1')).toHaveAttribute('data-active', 'true')

    const ctx = screen.getByRole('region', { name: /context sent to the model/i })
    expect(within(ctx).getByText('bread.txt')).toBeInTheDocument()
    expect(within(ctx).getByText('not cited')).toBeInTheDocument()

    const trace = screen.getByRole('region', { name: /pipeline trace/i })
    expect(within(trace).getByText('Query embedding')).toBeInTheDocument()
    expect(within(trace).getByText('Generation')).toBeInTheDocument()
    // expanding a stage shows its details
    await user.click(within(trace).getByText('Retrieval'))
    expect(within(trace).getByText('hits')).toBeInTheDocument()
  })

  it('remembers the chosen options between visits', async () => {
    backend()
    const user = userEvent.setup()
    const first = render()
    await user.selectOptions(await screen.findByLabelText('Retrieval'), 'sparse')
    first.unmount()
    render()
    expect(await screen.findByLabelText('Retrieval')).toHaveValue('sparse')
  })

  it('validates before sending and shows server errors', async () => {
    const f = backend((url) => (url === '/api/knowledge-bases/1/ask' ? { status: 503, body: { detail: 'LLM provider error: connection refused' } } : undefined))
    const user = userEvent.setup()
    render()
    await user.click(await screen.findByRole('button', { name: 'Ask' }))
    expect(screen.getByText('Enter a question.')).toBeInTheDocument()
    expect(f.mock.calls.some((c) => c[0] === '/api/knowledge-bases/1/ask')).toBe(false)

    await user.type(screen.getByLabelText('Question'), 'Anything?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/connection refused/i)).toBeInTheDocument()
  })

  it('opens a saved question from history', async () => {
    backend()
    const user = userEvent.setup()
    render()
    await user.click(await screen.findByText('Earlier question?'))
    expect(await screen.findByTestId('answer-text')).toHaveTextContent('Saved answer')
    expect(screen.getByText(/history keeps the answer/i)).toBeInTheDocument()
  })

  it('loads a history entry straight from the URL', async () => {
    backend()
    render('/knowledge-bases/1/playground?q=3')
    expect(await screen.findByTestId('answer-text')).toHaveTextContent('Saved answer')
  })

  it('shows abstentions with the reason', async () => {
    backend((url) => (url === '/api/knowledge-bases/1/ask'
      ? { body: makeAskResponse({ status: 'insufficient_context', abstained: true, abstain_reason: 'no_relevant_context', answer: 'I could not find enough evidence.', citations: [] }) }
      : undefined))
    const user = userEvent.setup()
    render()
    await user.type(await screen.findByLabelText('Question'), 'Who won the cup?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('Insufficient evidence')).toBeInTheDocument()
    expect(screen.getByText(/grader judged none of them relevant/i)).toBeInTheDocument()
  })
})
