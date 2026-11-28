import type { DocumentItem, EmbeddingJob } from '../types/api'

export const isBusyDoc = (d: DocumentItem): boolean => d.status === 'pending' || d.status === 'processing'
export const isActiveJob = (j: EmbeddingJob): boolean => j.status === 'queued' || j.status === 'running'

/** Newest embedding job for a document and model. */
export function latestJob(docId: number, jobs: EmbeddingJob[], model: string): EmbeddingJob | undefined {
  return jobs.filter((j) => j.document_id === docId && j.model === model).sort((a, b) => b.id - a.id)[0]
}