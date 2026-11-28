import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { tokenStore } from '../services/api'
import { mockFetch, renderWithProviders } from '../test/utils'
import LoginPage from './LoginPage'

const fill = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.type(screen.getByLabelText('Email'), 'a@b.co')
  await user.type(screen.getByLabelText('Password'), 'secret-password')
  await user.click(screen.getByRole('button', { name: /sign in/i }))
}

describe('LoginPage', () => {
  it('shows field errors and sends nothing when the form is empty', async () => {
    const f = mockFetch(() => undefined)
    const user = userEvent.setup()
    renderWithProviders(<LoginPage />, { withAuth: true })
    await user.click(screen.getByRole('button', { name: /sign in/i }))
    expect(screen.getByText('Enter a valid email address')).toBeInTheDocument()
    expect(screen.getByText('Enter your password')).toBeInTheDocument()
    expect(f).not.toHaveBeenCalled()
  })

  it('shows the server error for wrong credentials', async () => {
    mockFetch(() => ({ status: 401, body: { detail: 'Incorrect email or password' } }))
    const user = userEvent.setup()
    renderWithProviders(<LoginPage />, { withAuth: true })
    await fill(user)
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password')
    expect(tokenStore.get()).toBeNull()
  })

  it('stores the token after a successful login', async () => {
    const f = mockFetch((url) =>
      url === '/api/auth/login'
        ? { body: { access_token: 'tok', token_type: 'bearer' } }
        : { body: { id: 1, email: 'a@b.co', role: 'user' } })
    const user = userEvent.setup()
    renderWithProviders(<LoginPage />, { withAuth: true })
    await fill(user)
    await vi.waitFor(() => expect(tokenStore.get()).toBe('tok'))
    expect(f.mock.calls.map((c) => c[0])).toEqual(['/api/auth/login', '/api/auth/me'])
  })
})