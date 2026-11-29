import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { makeKb } from '../test/fixtures'
import { mockFetch, renderWithProviders } from '../test/utils'
import KnowledgeBasesPage from './KnowledgeBasesPage'

const MODELS = [{ name: 'hashing-bow', provider: 'hashing', dim: 256, metric: 'cosine', hf_id: null, description: 'Lexical baseline' }]

describe('KnowledgeBasesPage', () => {
  it('shows a spinner, then the knowledge bases', async () => {
    mockFetch((url) => (url === '/api/embedding-models' ? { body: MODELS } : { body: [makeKb({ name: 'Alpha' }), makeKb({ id: 2, name: 'Beta' })] }))
    renderWithProviders(<KnowledgeBasesPage />)
    expect(screen.getByRole('status')).toBeInTheDocument()
    expect(await screen.findByText('Alpha')).toBeInTheDocument()
    expect(screen.getByText('Beta')).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    mockFetch((url) => (url === '/api/embedding-models' ? { body: MODELS } : { body: [] }))
    renderWithProviders(<KnowledgeBasesPage />)
    expect(await screen.findByText(/no knowledge bases yet/i)).toBeInTheDocument()
  })

  it('shows an error with a working retry', async () => {
    let fail = true
    const f = mockFetch((url) => {
      if (url === '/api/embedding-models') return { body: MODELS }
      return fail ? { status: 500, body: { detail: 'database down' } } : { body: [makeKb()] }
    })
    const user = userEvent.setup()
    renderWithProviders(<KnowledgeBasesPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('database down')
    fail = false
    await user.click(screen.getByRole('button', { name: /retry/i }))
    expect(await screen.findByText('Alpha')).toBeInTheDocument()
    expect(f.mock.calls.filter((c) => c[0] === '/api/knowledge-bases').length).toBe(2)
  })

  it('validates the name, then creates a knowledge base', async () => {
    const f = mockFetch((url, init) => {
      if (url === '/api/embedding-models') return { body: MODELS }
      if (init.method === 'POST') return { status: 201, body: makeKb({ id: 7, name: 'Gamma' }) }
      return { body: [] }
    })
    const user = userEvent.setup()
    renderWithProviders(<KnowledgeBasesPage />)
    await screen.findByText(/no knowledge bases yet/i)
    await user.click(screen.getAllByRole('button', { name: /new knowledge base/i })[0])
    await user.click(screen.getByRole('button', { name: 'Create' }))
    expect(screen.getByText('Name is required')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Name'), '  Gamma ')
    await user.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(() => {
      const post = f.mock.calls.find((c) => (c[1] as RequestInit).method === 'POST')
      expect(JSON.parse(String((post![1] as RequestInit).body))).toEqual({ name: 'Gamma', description: null })
    })
  })
})