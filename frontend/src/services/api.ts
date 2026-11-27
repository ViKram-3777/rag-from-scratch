import type {
  AskRequest, AskResponse, Chunk, ChunkConfig, DocumentItem, EmbeddingJob, EvalDataset, EvalQuestion, EvalQuestionIn,
  EvalRun, EvalRunDetail, IndexStats, KnowledgeBase, ModelInfo, NewEvalRun, NewKnowledgeBase, QueryDetail,
  QuerySummary, RerankModel, TokenResponse, User,
} from '../types/api'

const TOKEN_KEY = 'rag.token'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

let unauthorizedHandler: (() => void) | null = null
export function setUnauthorizedHandler(fn: (() => void) | null): void {
  unauthorizedHandler = fn
}

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** FastAPI sends `detail` as a string, or as a list of validation errors. */
export function formatDetail(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        if (typeof d === 'string') return d
        if (d && typeof d === 'object' && 'msg' in d) {
          const loc = Array.isArray((d as { loc?: unknown[] }).loc)
            ? ((d as { loc: unknown[] }).loc.filter((x) => x !== 'body' && x !== 'form').join('.'))
            : ''
          return loc ? `${loc}: ${String((d as { msg: unknown }).msg)}` : String((d as { msg: unknown }).msg)
        }
        return JSON.stringify(d)
      })
      .join('; ')
  }
  return fallback
}

type Options = Omit<RequestInit, 'body'> & { auth?: boolean; body?: BodyInit | null }

async function request<T>(path: string, options: Options = {}): Promise<T> {
  const { auth = true, ...init } = options
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (auth && token) headers.set('Authorization', `Bearer ${token}`)

  let res: Response
  try {
    res = await fetch(path, { ...init, headers })
  } catch (err) {
    if (init.signal?.aborted) throw err // cancelled by the caller, not a network failure
    throw new ApiError(0, 'Cannot reach the server. Is the backend running?')
  }
  if (!res.ok) {
    let detail: unknown
    try {
      detail = ((await res.json()) as { detail?: unknown }).detail
    } catch {
      /* error body was not JSON */
    }
    if (res.status === 401 && auth) unauthorizedHandler?.()
    throw new ApiError(res.status, formatDetail(detail, `Request failed (${res.status})`))
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

const jsonBody = (data: unknown) => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data),
})

export const api = {
  register: (email: string, password: string) =>
    request<User>('/api/auth/register', { method: 'POST', auth: false, ...jsonBody({ email, password }) }),
  login: (email: string, password: string) =>
    request<TokenResponse>('/api/auth/login', {
      method: 'POST', auth: false, body: new URLSearchParams({ username: email, password }),
    }),
  me: () => request<User>('/api/auth/me'),

  listKbs: () => request<KnowledgeBase[]>('/api/knowledge-bases'),
  getKb: (id: number) => request<KnowledgeBase>(`/api/knowledge-bases/${id}`),
  createKb: (body: NewKnowledgeBase) =>
    request<KnowledgeBase>('/api/knowledge-bases', { method: 'POST', ...jsonBody(body) }),
  deleteKb: (id: number) => request<void>(`/api/knowledge-bases/${id}`, { method: 'DELETE' }),

  listDocuments: (kbId: number) => request<DocumentItem[]>(`/api/knowledge-bases/${kbId}/documents`),
  listChunks: (docId: number, limit: number, offset: number) =>
    request<Chunk[]>(`/api/documents/${docId}/chunks?limit=${limit}&offset=${offset}`),
  deleteDocument: (id: number) => request<void>(`/api/documents/${id}`, { method: 'DELETE' }),
  reindexDocument: (id: number, config?: ChunkConfig) =>
    request<DocumentItem>(`/api/documents/${id}/reindex`, { method: 'POST', ...(config ? jsonBody(config) : {}) }),
  uploadDocument: (kbId: number, file: File, config: ChunkConfig) => {
    const form = new FormData()
    form.append('file', file)
    form.append('strategy', config.strategy)
    form.append('chunk_size', String(config.chunk_size))
    form.append('overlap', String(config.overlap))
    form.append('parent_size', String(config.parent_size))
    return request<DocumentItem>(`/api/knowledge-bases/${kbId}/documents`, { method: 'POST', body: form })
  },

  listEmbeddingJobs: (kbId: number) => request<EmbeddingJob[]>(`/api/knowledge-bases/${kbId}/embedding-jobs`),
  retryJob: (id: number) => request<EmbeddingJob>(`/api/embedding-jobs/${id}/retry`, { method: 'POST' }),
  indexStats: (kbId: number) => request<IndexStats>(`/api/knowledge-bases/${kbId}/index-stats`),
  listEmbeddingModels: () => request<ModelInfo[]>('/api/embedding-models'),

  ask: (kbId: number, body: AskRequest, signal?: AbortSignal) =>
    request<AskResponse>(`/api/knowledge-bases/${kbId}/ask`, { method: 'POST', signal, ...jsonBody(body) }),
  listQueries: (kbId: number, limit = 50, offset = 0) =>
    request<QuerySummary[]>(`/api/knowledge-bases/${kbId}/queries?limit=${limit}&offset=${offset}`),
  getQuery: (id: number) => request<QueryDetail>(`/api/queries/${id}`),
  listRerankModels: () => request<RerankModel[]>('/api/rerank-models'),

  listDatasets: (kbId: number) => request<EvalDataset[]>(`/api/knowledge-bases/${kbId}/eval-datasets`),
  createDataset: (kbId: number, body: { name: string; description?: string | null }) =>
    request<EvalDataset>(`/api/knowledge-bases/${kbId}/eval-datasets`, { method: 'POST', ...jsonBody(body) }),
  getDataset: (id: number) => request<EvalDataset>(`/api/eval-datasets/${id}`),
  updateDataset: (id: number, body: { name: string; description?: string | null }) =>
    request<EvalDataset>(`/api/eval-datasets/${id}`, { method: 'PATCH', ...jsonBody(body) }),
  deleteDataset: (id: number) => request<void>(`/api/eval-datasets/${id}`, { method: 'DELETE' }),
  listQuestions: (datasetId: number) => request<EvalQuestion[]>(`/api/eval-datasets/${datasetId}/questions`),
  addQuestion: (datasetId: number, body: EvalQuestionIn) =>
    request<EvalQuestion>(`/api/eval-datasets/${datasetId}/questions`, { method: 'POST', ...jsonBody(body) }),
  importQuestions: (datasetId: number, questions: EvalQuestionIn[]) =>
    request<{ imported: number }>(`/api/eval-datasets/${datasetId}/questions/import`, { method: 'POST', ...jsonBody({ questions }) }),
  updateQuestion: (id: number, body: EvalQuestionIn) =>
    request<EvalQuestion>(`/api/eval-questions/${id}`, { method: 'PUT', ...jsonBody(body) }),
  deleteQuestion: (id: number) => request<void>(`/api/eval-questions/${id}`, { method: 'DELETE' }),
  listRuns: (datasetId: number) => request<EvalRun[]>(`/api/eval-datasets/${datasetId}/runs`),
  createRun: (datasetId: number, body: NewEvalRun) =>
    request<EvalRun>(`/api/eval-datasets/${datasetId}/runs`, { method: 'POST', ...jsonBody(body) }),
  getRun: (id: number) => request<EvalRunDetail>(`/api/eval-runs/${id}`),
  cancelRun: (id: number) => request<EvalRun>(`/api/eval-runs/${id}/cancel`, { method: 'POST' }),
  deleteRun: (id: number) => request<void>(`/api/eval-runs/${id}`, { method: 'DELETE' }),
}