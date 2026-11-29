import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockFetch, renderWithProviders } from '../test/utils'
import { UploadPanel } from './UploadPanel'

// applyAccept: false lets us upload a disallowed file to exercise our own validation.
const setup = () => userEvent.setup({ applyAccept: false })
const chooser = () => screen.getByLabelText('Choose files')

describe('UploadPanel', () => {
  it('rejects unsupported and oversized files before any request', async () => {
    const f = mockFetch(() => undefined)
    const user = setup()
    renderWithProviders(<UploadPanel kbId={3} />)
    const big = new File(['x'], 'big.txt')
    Object.defineProperty(big, 'size', { value: 26 * 1024 * 1024 })
    await user.upload(chooser(), [new File(['x'], 'virus.exe'), big])
    expect(screen.getByText(/unsupported file type/i)).toBeInTheDocument()
    expect(screen.getByText(/exceeds the 25 mb limit/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^upload/i })).toBeDisabled()
    expect(f).not.toHaveBeenCalled()
  })

  it('uploads valid files one by one and reports duplicates', async () => {
    let n = 0
    const f = mockFetch(() => (++n === 1 ? { status: 202, body: { id: 1 } } : { status: 409, body: { detail: 'Duplicate of existing document 3' } }))
    const user = setup()
    renderWithProviders(<UploadPanel kbId={3} />)
    await user.upload(chooser(), [new File(['one'], 'a.txt'), new File(['two'], 'b.txt')])
    expect(screen.getAllByText('Ready to upload')).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: 'Upload 2 files' }))
    expect(await screen.findByText('Uploaded')).toBeInTheDocument()
    expect(await screen.findByText(/duplicate of existing document 3/i)).toBeInTheDocument()
    expect(f).toHaveBeenCalledTimes(2)
    expect(f.mock.calls[0][0]).toBe('/api/knowledge-bases/3/documents')
  })

  it('blocks the upload while the chunking options are invalid', async () => {
    const user = setup()
    renderWithProviders(<UploadPanel kbId={3} />)
    await user.upload(chooser(), new File(['x'], 'a.txt'))
    await user.click(screen.getByRole('button', { name: /chunking options/i }))
    const size = screen.getByLabelText(/chunk size/i)
    await user.clear(size)
    await user.type(size, '50')
    expect(screen.getByText(/between 100 and 8000/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^upload/i })).toBeDisabled()
  })
})