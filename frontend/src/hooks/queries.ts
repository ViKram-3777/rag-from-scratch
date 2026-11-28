import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { isActiveJob, isBusyDoc } from '../lib/jobs'
import { api } from '../services/api'
import type { AskRequest, ChunkConfig, EmbeddingJob, EvalQuestionIn, EvalRun, NewEvalRun, NewKnowledgeBase } from '../types/api'

export const qk = {
  kbs: ['kbs'] as const,
  kb: (id: number) => ['kb', id] as const,
  docs: (kbId: number) => ['docs', kbId] as const,
  jobs: (kbId: number) => ['jobs', kbId] as const,
  stats: (kbId: number) => ['stats', kbId] as const,
  models: ['models'] as const,
  chunks: (docId: number, offset: number) => ['chunks', docId, offset] as const,
  queries: (kbId: number) => ['queries', kbId] as const,
  query: (id: number) => ['query', id] as const,
  rerankers: ['rerankers'] as const,
  datasets: (kbId: number) => ['datasets', kbId] as const,
  dataset: (id: number) => ['dataset', id] as const,
  questions: (datasetId: number) => ['questions', datasetId] as const,
  runs: (datasetId: number) => ['runs', datasetId] as const,
  run: (id: number) => ['run', id] as const,
}

export const isActiveRun = (r: Pick<EvalRun, 'status'>) => r.status === 'queued' || r.status === 'running'

export const useKbs = () => useQuery({ queryKey: qk.kbs, queryFn: () => api.listKbs() })
export const useModels = () => useQuery({ queryKey: qk.models, queryFn: () => api.listEmbeddingModels() })

export const useKb = (id: number) =>
  useQuery({ queryKey: qk.kb(id), queryFn: () => api.getKb(id), enabled: Number.isFinite(id) })

export const useDocuments = (kbId: number) =>
  useQuery({
    queryKey: qk.docs(kbId),
    queryFn: () => api.listDocuments(kbId),
    enabled: Number.isFinite(kbId),
    refetchInterval: (q) => (q.state.data?.some(isBusyDoc) ? 2000 : false),
  })

export const useEmbeddingJobs = (kbId: number, shouldPoll: (jobs?: EmbeddingJob[]) => boolean) =>
  useQuery({
    queryKey: qk.jobs(kbId),
    queryFn: () => api.listEmbeddingJobs(kbId),
    enabled: Number.isFinite(kbId),
    refetchInterval: (q) => (shouldPoll(q.state.data) ? 2000 : false),
  })

export const useIndexStats = (kbId: number, poll: boolean) =>
  useQuery({
    queryKey: qk.stats(kbId),
    queryFn: () => api.indexStats(kbId),
    enabled: Number.isFinite(kbId),
    refetchInterval: poll ? 3000 : false,
  })

export const useChunks = (docId: number, offset: number, limit: number) =>
  useQuery({
    queryKey: qk.chunks(docId, offset),
    queryFn: () => api.listChunks(docId, limit, offset),
    placeholderData: keepPreviousData,
  })

export function useCreateKb() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: NewKnowledgeBase) => api.createKb(body),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.kbs }),
  })
}

export function useDeleteKb() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.deleteKb(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.kbs }),
  })
}

function useRefreshKb(kbId: number) {
  const qc = useQueryClient()
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: qk.docs(kbId) }),
      qc.invalidateQueries({ queryKey: qk.jobs(kbId) }),
      qc.invalidateQueries({ queryKey: qk.stats(kbId) }),
      qc.invalidateQueries({ queryKey: ['chunks'] }),
    ])
}

export function useDeleteDocument(kbId: number) {
  const refresh = useRefreshKb(kbId)
  return useMutation({ mutationFn: (id: number) => api.deleteDocument(id), onSuccess: refresh })
}

export function useReindexDocument(kbId: number) {
  const refresh = useRefreshKb(kbId)
  return useMutation({
    mutationFn: (v: { id: number; config?: ChunkConfig }) => api.reindexDocument(v.id, v.config),
    onSuccess: refresh,
  })
}

export function useRetryJob(kbId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.retryJob(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.jobs(kbId) }),
  })
}

export const useRerankModels = () =>
  useQuery({ queryKey: qk.rerankers, queryFn: () => api.listRerankModels(), staleTime: Infinity })

export const useQueryHistory = (kbId: number) =>
  useQuery({ queryKey: qk.queries(kbId), queryFn: () => api.listQueries(kbId), enabled: Number.isFinite(kbId) })

export const useQueryDetail = (id: number | null) =>
  useQuery({ queryKey: qk.query(id ?? -1), queryFn: () => api.getQuery(id!), enabled: id != null, staleTime: Infinity })

/** Ask a question. Pass an AbortSignal to let the user cancel a slow request. */
export function useAsk(kbId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { body: AskRequest; signal?: AbortSignal }) => api.ask(kbId, v.body, v.signal),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.queries(kbId) }),
  })
}

// ---- evaluation ----
export const useDatasets = (kbId: number) =>
  useQuery({ queryKey: qk.datasets(kbId), queryFn: () => api.listDatasets(kbId), enabled: Number.isFinite(kbId) })
export const useDataset = (id: number) =>
  useQuery({ queryKey: qk.dataset(id), queryFn: () => api.getDataset(id), enabled: Number.isFinite(id) })
export const useQuestions = (datasetId: number) =>
  useQuery({ queryKey: qk.questions(datasetId), queryFn: () => api.listQuestions(datasetId), enabled: Number.isFinite(datasetId) })
export const useRuns = (datasetId: number) =>
  useQuery({
    queryKey: qk.runs(datasetId), queryFn: () => api.listRuns(datasetId), enabled: Number.isFinite(datasetId),
    refetchInterval: (q) => (q.state.data?.some(isActiveRun) ? 2000 : false),
  })
export const useRun = (id: number | null) =>
  useQuery({
    queryKey: qk.run(id ?? -1), queryFn: () => api.getRun(id!), enabled: id != null && Number.isFinite(id),
    refetchInterval: (q) => (q.state.data && isActiveRun(q.state.data) ? 2000 : false),
  })

/** Several runs with their per-question results (for comparison). */
export const useRunDetails = (ids: number[]) =>
  useQueries({
    queries: ids.map((id) => ({
      queryKey: qk.run(id), queryFn: () => api.getRun(id),
      refetchInterval: (q: { state: { data?: EvalRun } }) => (q.state.data && isActiveRun(q.state.data) ? 2000 : false),
    })),
  })

function useEvalRefresh(kbId: number, datasetId?: number) {
  const qc = useQueryClient()
  return () => Promise.all([
    qc.invalidateQueries({ queryKey: qk.datasets(kbId) }),
    ...(datasetId != null ? [
      qc.invalidateQueries({ queryKey: qk.dataset(datasetId) }),
      qc.invalidateQueries({ queryKey: qk.questions(datasetId) }),
      qc.invalidateQueries({ queryKey: qk.runs(datasetId) }),
    ] : []),
  ])
}

export function useCreateDataset(kbId: number) {
  const refresh = useEvalRefresh(kbId)
  return useMutation({ mutationFn: (b: { name: string; description?: string | null }) => api.createDataset(kbId, b), onSuccess: refresh })
}
export function useUpdateDataset(kbId: number, id: number) {
  const refresh = useEvalRefresh(kbId, id)
  return useMutation({ mutationFn: (b: { name: string; description?: string | null }) => api.updateDataset(id, b), onSuccess: refresh })
}
export function useDeleteDataset(kbId: number) {
  const refresh = useEvalRefresh(kbId)
  return useMutation({ mutationFn: (id: number) => api.deleteDataset(id), onSuccess: refresh })
}
export function useSaveQuestion(kbId: number, datasetId: number) {
  const refresh = useEvalRefresh(kbId, datasetId)
  return useMutation({
    mutationFn: (v: { id?: number; body: EvalQuestionIn }) =>
      v.id != null ? api.updateQuestion(v.id, v.body) : api.addQuestion(datasetId, v.body),
    onSuccess: refresh,
  })
}
export function useImportQuestions(kbId: number, datasetId: number) {
  const refresh = useEvalRefresh(kbId, datasetId)
  return useMutation({ mutationFn: (qs: EvalQuestionIn[]) => api.importQuestions(datasetId, qs), onSuccess: refresh })
}
export function useDeleteQuestion(kbId: number, datasetId: number) {
  const refresh = useEvalRefresh(kbId, datasetId)
  return useMutation({ mutationFn: (id: number) => api.deleteQuestion(id), onSuccess: refresh })
}
export function useCreateRuns(kbId: number, datasetId: number) {
  const refresh = useEvalRefresh(kbId, datasetId)
  // several runs at once (strategy comparison); they queue and run one after another in the worker
  return useMutation({
    mutationFn: async (runs: NewEvalRun[]) => {
      const out: EvalRun[] = []
      for (const r of runs) out.push(await api.createRun(datasetId, r))
      return out
    },
    onSettled: refresh,
  })
}
export function useCancelRun(kbId: number, datasetId: number) {
  const refresh = useEvalRefresh(kbId, datasetId)
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.cancelRun(id),
    onSuccess: (r) => { void qc.invalidateQueries({ queryKey: qk.run(r.id) }); return refresh() },
  })
}
export function useDeleteRun(kbId: number, datasetId: number) {
  const refresh = useEvalRefresh(kbId, datasetId)
  return useMutation({ mutationFn: (id: number) => api.deleteRun(id), onSuccess: refresh })
}

export { isActiveJob, isBusyDoc }