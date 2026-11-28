import type { ChunkConfig } from '../types/api'

export const ALLOWED_EXTENSIONS = ['pdf', 'docx', 'txt', 'md', 'csv', 'json', 'html']
export const MAX_UPLOAD_MB = 25 // keep in sync with the backend's MAX_UPLOAD_MB
export const DEFAULT_CHUNK_CONFIG: ChunkConfig = { strategy: 'recursive', chunk_size: 800, overlap: 100, parent_size: 2400 }

export function validateFile(file: File): string | null {
  const ext = file.name.includes('.') ? (file.name.split('.').pop() ?? '').toLowerCase() : ''
  if (!ALLOWED_EXTENSIONS.includes(ext)) return `Unsupported file type. Allowed: ${ALLOWED_EXTENSIONS.join(', ')}`
  if (file.size === 0) return 'File is empty'
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) return `File exceeds the ${MAX_UPLOAD_MB} MB limit`
  return null
}

/** Mirrors the backend's ChunkConfig rules so errors show before a request is sent. */
export function validateChunkConfig(c: ChunkConfig): string[] {
  const errors: string[] = []
  if (!Number.isInteger(c.chunk_size) || c.chunk_size < 100 || c.chunk_size > 8000) {
    errors.push('Chunk size must be a whole number between 100 and 8000')
  }
  if (!Number.isInteger(c.overlap) || c.overlap < 0) {
    errors.push('Overlap must be a whole number, 0 or more')
  } else if (Number.isInteger(c.chunk_size) && c.overlap >= c.chunk_size) {
    errors.push('Overlap must be smaller than the chunk size')
  }
  if (c.strategy === 'parent_child') {
    if (!Number.isInteger(c.parent_size) || c.parent_size < 200 || c.parent_size > 32000) {
      errors.push('Parent size must be a whole number between 200 and 32000')
    } else if (c.parent_size <= c.chunk_size) {
      errors.push('Parent size must be larger than the chunk size')
    }
  }
  return errors
}

export const isValidEmail = (s: string): boolean => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim())