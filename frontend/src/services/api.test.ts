import { mockFetch } from '../test/utils'
import { api, ApiError, formatDetail, setUnauthorizedHandler, tokenStore } from './api'

const init = (fn: ReturnType<typeof mockFetch>, call = 0) => fn.mock.calls[call][1] as RequestInit

describe('api client', () => {
  it('logs in with form-encoded credentials and no auth header', async () => {
    tokenStore.set('stale')
    const f = mockFetch(() => ({ body: { access_token: 'tok', token_type: 'bearer' } }))
    const res = await api.login('a@b.co', 'pw123456789')
    expect(res.access_token).toBe('tok')
    expect(f.mock.calls[0][0]).toBe('/api/auth/login')
    expect(init(f).method).toBe('POST')
    expect(String(init(f).body)).toBe('username=a%40b.co&password=pw123456789')
    expect(new Headers(init(f).headers).has('Authorization')).toBe(false)
  })

  it('sends the bearer token on authenticated requests', async () => {
    tokenStore.set('abc')
    const f = mockFetch(() => ({ body: { id: 1, email: 'a@b.co', role: 'user' } }))
    await api.me()
    expect(new Headers(init(f).headers).get('Authorization')).toBe('Bearer abc')
  })

  it('calls the unauthorized handler on a 401 from an authenticated request', async () => {
    tokenStore.set('expired')
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    mockFetch(() => ({ status: 401, body: { detail: 'Invalid or expired token' } }))
    await expect(api.listKbs()).rejects.toMatchObject({ status: 401, message: 'Invalid or expired token' })
    expect(handler).toHaveBeenCalledOnce()
    setUnauthorizedHandler(null)
  })

  it('does not treat a failed login as an expired session', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    mockFetch(() => ({ status: 401, body: { detail: 'Incorrect email or password' } }))
    await expect(api.login('a@b.co', 'x')).rejects.toThrow('Incorrect email or password')
    expect(handler).not.toHaveBeenCalled()
    setUnauthorizedHandler(null)
  })

  it('formats validation error lists', () => {
    expect(formatDetail('plain', 'x')).toBe('plain')
    expect(formatDetail([{ loc: ['body', 'chunk_size'], msg: 'too small' }, { loc: [], msg: 'other' }], 'x'))
      .toBe('chunk_size: too small; other')
    expect(formatDetail(undefined, 'fallback')).toBe('fallback')
  })

  it('reports an unreachable server as status 0', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('failed to fetch')))
    const err = await api.listKbs().catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.status).toBe(0)
    expect(err.message).toMatch(/cannot reach the server/i)
  })

  it('returns undefined for 204 responses', async () => {
    mockFetch(() => ({ status: 204 }))
    await expect(api.deleteKb(3)).resolves.toBeUndefined()
  })

  it('uploads a file as multipart form data with the chunking fields', async () => {
    const f = mockFetch(() => ({ status: 202, body: { id: 1 } }))
    const file = new File(['hello'], 'a.txt', { type: 'text/plain' })
    await api.uploadDocument(5, file, { strategy: 'fixed', chunk_size: 300, overlap: 50, parent_size: 2400 })
    expect(f.mock.calls[0][0]).toBe('/api/knowledge-bases/5/documents')
    const body = init(f).body as FormData
    expect((body.get('file') as File).name).toBe('a.txt')
    expect(body.get('strategy')).toBe('fixed')
    expect(body.get('chunk_size')).toBe('300')
    expect(new Headers(init(f).headers).has('Content-Type')).toBe(false) // the browser adds the multipart boundary
  })
})