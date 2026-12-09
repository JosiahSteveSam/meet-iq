import { ApiError } from '../api/client'

export function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong.'
}
