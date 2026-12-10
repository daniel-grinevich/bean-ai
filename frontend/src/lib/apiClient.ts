// Client for the bean backend: the only place the app calls fetch(). Every request goes through the
// Vite dev proxy at /api. Every response is parsed with a Zod schema, and every failure rejects with
// ApiError, so callers get typed data and can rely on `status`.
import * as z from 'zod/mini'
import { ApiError } from '@/lib/apiError'
import { apiErrorBody } from '@/schemas/error'

// Sends a request and returns the raw response for callers that read the body themselves (streams).
export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  let res: Response
  try {
    res = await fetch(path, init)
  } catch (err) {
    throw toNetworkError(err)
  }
  if (!res.ok) throw new ApiError(await errorMessage(res), res.status)
  return res
}

// Sends a request and parses the body with `schema`. A 204 has no body: its value is `undefined`,
// so use z.undefined() for endpoints that answer 204.
export async function apiClient<S extends z.ZodMiniType>(
  path: string,
  schema: S,
  init?: RequestInit,
): Promise<z.output<S>> {
  const res = await apiFetch(path, init)
  let body: unknown
  try {
    body = res.status === 204 ? undefined : await res.json()
  } catch (err) {
    if (err instanceof SyntaxError) throw new ApiError(err.message, res.status, { cause: err })
    throw toNetworkError(err)
  }
  return parseResponse(schema, body, path, res.status)
}

// Checks data from the server against its schema. A mismatch means the backend and this client
// disagree about the API: report it as an ApiError (with the Zod issues as its cause), not as data.
export function parseResponse<S extends z.ZodMiniType>(
  schema: S,
  body: unknown,
  path: string,
  status: number,
): z.output<S> {
  const result = z.safeParse(schema, body)
  if (result.success) return result.data
  console.error(`Unexpected response from ${path}`, z.prettifyError(result.error))
  throw new ApiError(`The server sent an unexpected response (${path})`, status, {
    cause: result.error,
  })
}

// fetch() and body reads reject with a TypeError when the network fails (some runtimes, such as
// happy-dom, use a DOMException named NetworkError). An abort rejects with an AbortError instead;
// that passes through unchanged because callers check their own signal.
export function toNetworkError(err: unknown): unknown {
  const network =
    err instanceof TypeError || (err instanceof DOMException && err.name === 'NetworkError')
  return network ? new ApiError(err.message, 0, { cause: err }) : err
}

// FastAPI errors are {"detail": "..."} or, for validation errors, {"detail": [{"msg": ...}]}; fall
// back to the status line.
async function errorMessage(res: Response): Promise<string> {
  const fallback = `Request failed: ${res.status} ${res.statusText}`.trim()
  let body: unknown
  try {
    body = await res.json()
  } catch {
    return fallback // not JSON
  }
  const parsed = z.safeParse(apiErrorBody, body)
  if (!parsed.success) return fallback
  const { detail } = parsed.data
  return typeof detail === 'string' ? detail : detail.map((issue) => issue.msg).join('; ')
}
