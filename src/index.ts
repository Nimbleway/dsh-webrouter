import { spawn } from 'node:child_process'
import { accessSync, constants, statSync } from 'node:fs'
import { isAbsolute } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Context } from '@deepseek-ai/cordis'
import z from '@deepseek-ai/schemastery'
import { WebError, type WebFetchResult, type WebSearchResult } from '@deepseek-ai/dsh-web'

export const name = 'webrouter'
export const inject = ['web']
export const Config = z.object({ python: z.string().default('') })
type Config = ReturnType<typeof Config>

const runtime = fileURLToPath(new URL('../runtime/bridge.py', import.meta.url))
const maxOutputBytes = 1_500_000
const proxyPattern = /^(https?_proxy|all_proxy)$/i
const exposedErrors = {
  WEB_INVALID_URL: 'Expected a public HTTP or HTTPS URL without credentials.',
  WEB_BLOCKED_URL: 'Fetch requires a public IPv4 destination on a standard web port.',
  WEB_REDIRECT_BLOCKED: 'Fetch only follows bounded same-origin redirects.',
  WEB_FETCH_TOO_LARGE: 'The response exceeded the fetch byte limit.',
  WEB_FETCH_TIMEOUT: 'WebRouter fetch timed out.',
  WEB_UNSUPPORTED_CONTENT_TYPE: 'Fetch requires an uncompressed HTML or text response.',
  WEBROUTER_RUNTIME_UNAVAILABLE: 'Install the pinned WebRouter release in the configured Python environment.',
} as const
type BridgeErrors = keyof typeof exposedErrors
type Request = { method: 'search'; query: string; limit: number } | { method: 'fetch'; url: string }

export function apply(ctx: Context, config: Config): void {
  const python = config.python
  const available = () => {
    try {
      if (!python || !isAbsolute(python) || !statSync(python).isFile()) return false
      accessSync(python, constants.X_OK)
      return true
    } catch {
      return false
    }
  }
  const lifecycle = new AbortController()
  ctx.effect(() => () => lifecycle.abort())
  const run = <T>(request: Request, signal?: AbortSignal) =>
    invoke<T>(python, request, signal ? AbortSignal.any([signal, lifecycle.signal]) : lifecycle.signal)

  ctx.effect(() => ctx.web.registerSearchProvider({
    id: name, title: 'WebRouter', available,
    description: { en: 'Anonymous search with a fixed Nimble, Tavily, and Parallel MCP fallback order.' },
    search: ({ query, maxResults }, signal) =>
      run<WebSearchResult>({ method: 'search', query, limit: Math.min(maxResults ?? 8, 20) }, signal),
  }))
  ctx.effect(() => ctx.web.registerFetchProvider({
    id: name, title: 'WebRouter', available,
    description: { en: 'Anonymous direct fetch of public IPv4 pages as HTML or text.' },
    fetch: ({ url }, signal) => run<WebFetchResult>({ method: 'fetch', url }, signal),
  }))
}

function invoke<T>(python: string, request: Request, signal: AbortSignal): Promise<T> {
  const aborted = () => new WebError('WebRouter call aborted.', 'WEB_ABORTED')
  const failed = () => new WebError('WebRouter could not complete the request.', 'WEB_PROVIDER_ERROR')
  if (signal.aborted) return Promise.reject(aborted())
  const input = JSON.stringify(request)
  if (Buffer.byteLength(input) > 262_144) return Promise.reject(failed())
  if (Object.entries(process.env).some(([key, value]) => value && proxyPattern.test(key))) {
    return Promise.reject(new WebError(
      'This WebRouter runtime requires direct egress. Select a provider that supports the configured proxy.',
      'WEBROUTER_PROXY_UNSUPPORTED',
    ))
  }

  return new Promise((resolve, reject) => {
    const env = process.platform === 'win32' ? { SystemRoot: process.env.SystemRoot } : {}
    const child = spawn(python, ['-I', '-B', runtime], { env, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'] })
    let failure: WebError | undefined
    const stop = (error: WebError) => {
      failure ??= error
      child.kill('SIGKILL')
    }
    const abort = () => stop(aborted())
    signal.addEventListener('abort', abort, { once: true })
    const timer = setTimeout(() => stop(request.method === 'fetch'
      ? new WebError(exposedErrors.WEB_FETCH_TIMEOUT, 'WEB_FETCH_TIMEOUT')
      : new WebError('WebRouter search timed out.', 'WEBROUTER_SEARCH_TIMEOUT')), request.method === 'fetch' ? 25_000 : 24_000)

    const chunks: Buffer[] = []
    let length = 0
    child.stdout.on('data', (chunk: Buffer) => {
      length += chunk.length
      if (length > maxOutputBytes) stop(failed())
      else chunks.push(chunk)
    })
    child.stdin.on('error', () => stop(failed()))
    child.on('error', () => {
      failure ??= new WebError(exposedErrors.WEBROUTER_RUNTIME_UNAVAILABLE, 'WEBROUTER_RUNTIME_UNAVAILABLE')
    })
    child.on('close', (code) => {
      clearTimeout(timer)
      signal.removeEventListener('abort', abort)
      if (failure) return reject(failure)
      if (code !== 0) return reject(failed())
      try {
        const reply = JSON.parse(Buffer.concat(chunks).toString('utf8')) as { result?: T; error?: BridgeErrors }
        if (reply.result) return resolve(reply.result)
        if (reply.error && Object.hasOwn(exposedErrors, reply.error)) {
          return reject(new WebError(exposedErrors[reply.error], reply.error))
        }
      } catch {
        return reject(failed())
      }
      reject(failed())
    })
    child.stdin.end(input)
  })
}
