import { ToolStep } from '@deepseek-ai/dsh-tools/pipeline'
import assert from 'node:assert/strict'

export const inject = ['tools', 'agents', 'web']

export function apply(ctx) {
  setTimeout(async () => {
    try {
      const { agent } = await ctx.agents.create({
        sessionId: 'webrouter-check',
        meta: { cwd: process.cwd() },
      })
      const toolStep = ToolStep.capture(ctx.tools, agent)
      const execute = async (name, args) => {
        const batch = await ctx.tools.execute({
          calls: [{ type: 'tool-call', id: name, name, arguments: JSON.stringify(args) }],
          signal: new AbortController().signal,
          agent, toolStep,
        })
        return batch.results[0].result
      }
      assert(ctx.web.listProviders().search.some(({ id }) => id === 'webrouter'))
      assert(ctx.web.listProviders().fetch.some(({ id }) => id === 'webrouter'))
      const controller = new AbortController()
      const cancelled = ctx.web.fetch({ url: 'https://example.com/' }, controller.signal)
      controller.abort()
      await assert.rejects(cancelled, { code: 'WEB_ABORTED' })
      console.log('ABORTED WEB_ABORTED')
      const blocked = await execute('web_fetch', { url: 'http://127.0.0.1/' })
      console.log('BLOCKED', blocked.error?.info?.code)
      assert(blocked.error?.info?.code === 'WEB_BLOCKED_URL')
      const fetch = await execute('web_fetch', { url: 'https://example.com/' })
      console.log('FETCH', fetch.meta?.statusCode, fetch.meta?.url)
      assert(!fetch.error && JSON.stringify(fetch).includes('Example Domain'))
      const search = await execute('web_search', { queries: ['IANA Example Domains documentation'] })
      console.log('SEARCH', search.isError ? search.error : 'Tavily fallback returned citations')
      assert(!search.error && JSON.stringify(search).includes('https://'))
      assert(JSON.stringify(search).includes('Tavily fixture'))
      process.exit(0)
    } catch (error) {
      console.error(error)
      process.exit(1)
    }
  }, 1200)
}
