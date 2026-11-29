import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { makeDoc, makeJob } from '../test/fixtures'
import { DocumentTable } from './DocumentTable'

const noop = () => {}
const props = { jobs: [], model: 'hashing-bow', onView: noop, onReindex: noop, onDelete: noop, onRetryJob: noop }

describe('DocumentTable', () => {
  it('shows an empty state', () => {
    render(<DocumentTable {...props} docs={[]} />)
    expect(screen.getByText('No documents yet')).toBeInTheDocument()
  })

  it('shows every document status and the failure reason', () => {
    const docs = [
      makeDoc({ id: 1, filename: 'p.txt', status: 'pending' }),
      makeDoc({ id: 2, filename: 'q.txt', status: 'processing' }),
      makeDoc({ id: 3, filename: 'r.txt', status: 'ready' }),
      makeDoc({ id: 4, filename: 's.txt', status: 'failed', error: 'No extractable text' }),
    ]
    render(<DocumentTable {...props} docs={docs} />)
    for (const label of ['Pending', 'Processing', 'Ready', 'Failed']) expect(screen.getByText(label)).toBeInTheDocument()
    expect(screen.getByText('No extractable text')).toBeInTheDocument()
    const row = screen.getByText('p.txt').closest('tr')!
    expect(within(row).getByRole('button', { name: 'Chunks' })).toBeDisabled()
    expect(within(row).getByRole('button', { name: 'Delete' })).toBeDisabled()
  })

  it('shows embedding progress for each job state', async () => {
    const docs = [1, 2, 3, 4, 5].map((id) => makeDoc({ id, filename: `d${id}.txt` }))
    const jobs = [
      makeJob({ id: 1, document_id: 1, status: 'queued' }),
      makeJob({ id: 2, document_id: 2, status: 'running', chunks_done: 2, chunks_total: 4 }),
      makeJob({ id: 3, document_id: 3, status: 'done', chunks_total: 7 }),
      makeJob({ id: 4, document_id: 4, status: 'failed', error: 'model down' }),
    ]
    const onRetryJob = vi.fn()
    render(<DocumentTable {...props} docs={docs} jobs={jobs} onRetryJob={onRetryJob} />)
    expect(screen.getByText('Queued')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50')
    expect(screen.getByText('7 vectors')).toBeInTheDocument()
    expect(screen.getByText('Embedding failed')).toHaveAttribute('title', 'model down')
    expect(screen.getByText('Waiting…')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(onRetryJob).toHaveBeenCalledWith(jobs[3])
  })

  it('filters by name and reports when nothing matches', async () => {
    const docs = [makeDoc({ id: 1, filename: 'alpha.txt' }), makeDoc({ id: 2, filename: 'beta.txt' })]
    const user = userEvent.setup()
    render(<DocumentTable {...props} docs={docs} />)
    await user.type(screen.getByLabelText('Search documents'), 'bet')
    expect(screen.queryByText('alpha.txt')).not.toBeInTheDocument()
    expect(screen.getByText('beta.txt')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Search documents'))
    await user.type(screen.getByLabelText('Search documents'), 'zzz')
    expect(screen.getByText(/no documents match/i)).toBeInTheDocument()
  })

  it('calls the row actions', async () => {
    const doc = makeDoc()
    const onView = vi.fn(), onReindex = vi.fn(), onDelete = vi.fn()
    const user = userEvent.setup()
    render(<DocumentTable {...props} docs={[doc]} onView={onView} onReindex={onReindex} onDelete={onDelete} />)
    await user.click(screen.getByRole('button', { name: 'Chunks' }))
    await user.click(screen.getByRole('button', { name: 'Re-index' }))
    await user.click(screen.getByRole('button', { name: 'Delete' }))
    expect(onView).toHaveBeenCalledWith(doc)
    expect(onReindex).toHaveBeenCalledWith(doc)
    expect(onDelete).toHaveBeenCalledWith(doc)
  })
})