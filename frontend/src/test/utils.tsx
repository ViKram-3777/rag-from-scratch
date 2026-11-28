import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import { AuthProvider } from '../services/auth'

export function renderWithProviders(ui: ReactElement, opts: { route?: string; withAuth?: boolean } = {}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const tree = (
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[opts.route ?? '/']}>
        {opts.withAuth ? <AuthProvider>{ui}</AuthProvider> : ui}
      </MemoryRouter>
    </QueryClientProvider>
  )
  return { queryClient, ...render(tree) }
}

type Reply = { status?: number; body?: unknown } | undefined

/** Replace fetch with a handler keyed on URL. Returns the mock so tests can inspect calls. */
export function mockFetch(handler: (url: string, init: RequestInit) => Reply) {
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const reply = handler(String(input), init)
    if (!reply) return new Response(JSON.stringify({ detail: `unhandled ${String(input)}` }), { status: 500 })
    const status = reply.status ?? 200
    return new Response(status === 204 ? null : JSON.stringify(reply.body ?? {}), {
      status, headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}