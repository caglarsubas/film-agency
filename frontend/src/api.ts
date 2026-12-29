import { useEffect, useRef, useState } from 'react'

export interface Work {
  work_id: string
  episode_id: string
  scene: string
  title: string
  current_attempt: number
}
export interface Project {
  project_id: string
  name: string
  works: Work[]
}
export interface Application {
  attempt: number
  revision: string
  result: string
  summary: string
  edition: string
  epoch: string
  active: string[]
}
export interface Rule {
  id: string
  title: string
  question: string
  method: string
  proof: string
  accept: string
  verify: string
}
export interface Route {
  model: string
  height: number
  mode: string
  provider: string
  pricing: string
  origin: string
}
export interface Trial extends Pick<Route, 'provider' | 'model' | 'height' | 'mode'> {
  job_id: string
  trial_id: string
  state: string
  estimate: string | null
  replay_key: string | null
}
export interface Draft {version: number; text: string}
export interface Question {id: string; text: string}
export interface Panel {state: string; message: string; allowed: false}
export interface Detail extends Work {
  project_id: string
  applications: Application[]
  draft: Draft
  questions: Question[]
  panel: Panel
  trials: Trial[]
}

// One browser tab owns its local session. Each editable field also binds to the
// project, work and attempt, so revisiting a scene cannot hydrate a neighbour.
const sessionKey = 'film-agency.session'
// A newly opened window may start with a copy of the opener's sessionStorage.
const navigation = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined
const copiedTab = window.opener && navigation?.type === 'navigate'
export const session = (!copiedTab && sessionStorage.getItem(sessionKey)) || crypto.randomUUID()
sessionStorage.setItem(sessionKey, session)

export class RequestError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export async function api<T>(path: string, init?: RequestInit, timeoutMs = 15000): Promise<T> {
  const timeout = AbortSignal.timeout(timeoutMs)
  const response = await fetch(path, {
    ...init,
    signal: init?.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
    mode: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
    headers: { 'X-Session-Id': session, ...(init?.body ? { 'Content-Type': 'application/json' } : {}) },
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new RequestError(response.status, typeof body.detail === 'string'
      ? body.detail : 'İstek tamamlanamadı. Bilgileri kontrol edip yeniden deneyin.')
  }
  return response.json()
}

export function errorText(error: unknown): string {
  return error instanceof RequestError ? error.message : 'Yerel uygulama yanıt vermiyor. Bağlantıyı kontrol edin.'
}

export function useResource<T>(path: string) {
  const [retry, setRetry] = useState(0)
  const [response, setResponse] = useState<{path: string; data?: T; error?: string}>()
  useEffect(() => {
    const controller = new AbortController()
    setResponse(undefined)
    api<T>(path, {signal: controller.signal}).then(
      data => { if (!controller.signal.aborted) setResponse({path, data}) },
      error => { if (!controller.signal.aborted) setResponse({path, error: errorText(error)}) },
    )
    return () => controller.abort()
  }, [path, retry])
  return { ...(response?.path === path ? response : {}), reload: () => setRetry(r => r + 1) }
}

// Keep retries idempotent even after a lost reply or a tab refresh.
export function useMutation<T>(path: string, attempt: number, method = 'POST') {
  const key = [session, path, attempt, 'request'].join('/')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<RequestError | null>(null)
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  async function submit(body: object, success: (data: T) => void) {
    setPending(true)
    setError(null)
    const payload = JSON.stringify({ ...body, attempt })
    const saved = JSON.parse(sessionStorage.getItem(key) ?? 'null')
    const request_id = saved?.payload === payload ? saved.request_id : crypto.randomUUID()
    sessionStorage.setItem(key, JSON.stringify({payload, request_id}))
    try {
      const result = await api<T>(path, { method, body: JSON.stringify({ ...body, attempt, request_id }) })
      // A slow reply must never remove a newer unsaved edit after switching scenes.
      if (!mounted.current) return
      if (JSON.parse(sessionStorage.getItem(key) ?? 'null')?.request_id === request_id)
        sessionStorage.removeItem(key)
      success(result)
    } catch (cause) {
      setError(cause instanceof RequestError ? cause : new RequestError(0, errorText(cause)))
    } finally {
      setPending(false)
    }
  }
  return { pending, error, submit, clearError: () => setError(null) }
}
