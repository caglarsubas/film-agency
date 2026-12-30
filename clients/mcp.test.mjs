import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { createServer } from 'node:http'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'

const review_key = 'a'.repeat(64)
const scope = {project: 'demo', work: 's1', clip: 'v1', review_key}
const base = '/api/library/demo/s1/clips/v1/'
const synthetic = 'Synthetic private note'
const report = {version: 1, allowed: false, projects: []}
const brief = {...scope, request_id: randomUUID(), frame: 0, base_version: 0, intent: synthetic,
  entry: '', exit: '', camera: '', lighting: '', continuity: ''}
const finding = {...scope, request_id: randomUUID(), cut_frame: 14, severity: 'major',
  observation: synthetic, owner: 'Reviewer'}

// Start a real MCP client and stdio subprocess against a disposable loopback HTTP fixture.
async function fixture(t, write = false) {
  const calls = []
  const server = createServer(async (req, res) => {
    let payload = ''
    for await (const chunk of req) payload += chunk
    const body = payload ? JSON.parse(payload) : {}
    calls.push({method: req.method, url: req.url, body, session: req.headers['x-session-id']})
    res.setHeader('content-type', 'application/json')
    const pathname = req.url.split('?')[0]
    const data = new Map([
      ['/api/v1/productions', report],
      ['/api/v1/shot-checks', report],
      [base+'storyboard/preflight', {allowed: false, review_key, panel: 'unchecked', shots: []}],
      ['/api/v1/comparisons', {version: 1, allowed: false, items: []}],
      ['/api/v1/takes', {version: 1, allowed: false, items: [], next_offset: null}],
      ['/api/routes', []],
      ['/api/rules', [{id: '1.9', title: 'Cut review'}]],
      [base+'storyboard', {...body, version: 1, allowed: false}],
      [base+'continuity', {...body, last_event_id: body.request_id, status: 'open', allowed: false}],
    ])
    if (req.url.includes('project=conflict') || !data.has(pathname)) {
      res.statusCode = 409
      return res.end(JSON.stringify({detail: synthetic}))
    }
    res.end(JSON.stringify(data.get(pathname)))
  })
  await new Promise((resolve, reject) => server.once('error', reject).listen(0, '127.0.0.1', resolve))
  const transport = new StdioClientTransport({
    command: process.execPath,
    args: [fileURLToPath(new URL('mcp.mjs', import.meta.url)), ...(write ? ['--allow-local-writes'] : [])],
    env: {PICTAL_PORT: String(server.address().port)}, stderr: 'pipe',
  })
  const client = new Client({name: 'offline-test', version: '1.0.0'})
  let stderr = ''
  transport.stderr.on('data', chunk => { stderr += chunk })
  t.after(async () => {
    await client.close()
    server.closeAllConnections()
    await new Promise(resolve => server.close(resolve))
    assert.equal(stderr, '')
  })
  await client.connect(transport)
  async function call(name, args, expectError = false) {
    const response = await client.callTool({name: 'pictal_'+name, arguments: args})
    assert.equal(response.isError, expectError, JSON.stringify(response.structuredContent))
    assert.deepEqual(JSON.parse(response.content[0].text), response.structuredContent)
    assert.ok(!JSON.stringify(response).includes(synthetic))
    return response.structuredContent
  }
  return {tools: (await client.listTools()).tools, calls, call}
}

test('stdio lists only seven bounded reads by default and forwards them to the local service', async t => {
  const {tools, calls, call} = await fixture(t)
  const names = ['productions', 'shot_checks', 'shot_detail', 'rules', 'comparisons', 'routes', 'takes']
  assert.deepEqual(tools.map(tool => tool.name).sort(), names.map(name => 'pictal_'+name).sort())
  for (const tool of tools) {
    assert.equal(tool.inputSchema.additionalProperties, false)
    assert.equal(tool.annotations.readOnlyHint, true)
    assert.equal(tool.annotations.idempotentHint, true)
    assert.equal(tool.annotations.openWorldHint, false)
  }
  const {project, work, clip} = scope
  assert.deepEqual(await call('productions'), report)
  assert.deepEqual(await call('shot_checks', {project, work, clip}), report)
  const filters = new URL(calls.at(-1).url, 'http://127.0.0.1').searchParams
  assert.deepEqual(Object.fromEntries(filters), {project, work, clip})
  assert.equal((await call('shot_detail', scope)).review_key, review_key)
  assert.equal(calls.at(-1).url, base+'storyboard/preflight?review_key='+review_key)
  await call('rules', {id: '1.9'})
  await call('comparisons', {project, work})
  await call('routes')
  await call('takes', {project, work, provider: 'brioi', offset: 4, limit: 1})
  const takeFilters = new URL(calls.at(-1).url, 'http://127.0.0.1').searchParams
  assert.equal(takeFilters.get('provider'), 'brioi')
  assert.equal(takeFilters.get('offset'), '4')
  assert.equal(takeFilters.get('limit'), '1')
  assert.equal(calls.length, 7)
  assert.ok(calls.every(c => c.method === 'GET' && c.session))
})

test('invalid scope, unknown fields, and disabled writes stay off the wire', async t => {
  const {calls, call} = await fixture(t)
  for (const [name, args] of [
    ['shot_checks', {clip: 'a'}], ['shot_checks', {work: 'a'}], ['productions', {unexpected: synthetic}],
    ['shot_detail', {...scope, review_key: 'incomplete'}], ['takes', {project: 'demo', work: 's1', limit: 101}],
    ['routes', {view: 'live'}], ['routes', {view: 'pilot', allowed: true}],
    ['routes', {view: 'draft', prompt: synthetic}], ['routes', {view: 'draft', use_credits: true}],
    ['save_brief', brief], ['add_finding', finding], ['unknown', {}],
  ]) await call(name, args, true)
  assert.equal(calls.length, 0)
  const conflict = await call('shot_checks', {project: 'conflict'}, true)
  assert.equal(conflict.allowed, false)
  assert.equal(calls.length, 1)
  assert.deepEqual(await call('productions'), report)
  const invalid = await call('routes', {view: 'draft'}, true)
  assert.equal(calls.at(-1).url, '/api/routes?view=draft')
  assert.deepEqual(invalid, {allowed:false, error:'INVALID_RESPONSE'})
})

test('explicit local writes require exact scope and valid payloads and return receipts', async t => {
  const {tools, calls, call} = await fixture(t, true)
  const mutations = tools.filter(tool => !tool.annotations.readOnlyHint)
  assert.deepEqual(mutations.map(tool => tool.name).sort(), ['pictal_add_finding', 'pictal_save_brief'])
  assert.ok(mutations.every(tool => tool.annotations.idempotentHint && !tool.annotations.destructiveHint))
  await call('save_brief', {...brief, intent: '  '}, true)
  await call('save_brief', {...brief, take_id: 'take'}, true)
  await call('save_brief', {...brief, base_version: '0'}, true)
  await call('add_finding', {...finding, cut_frame: 0}, true)
  await call('add_finding', {...finding, severity: 'approve'}, true)
  assert.equal(calls.length, 0)
  const saved = await call('save_brief', brief)
  assert.equal(saved.allowed, false)
  assert.equal(saved.version, 1)
  const observed = await call('add_finding', finding)
  assert.equal(observed.allowed, false)
  assert.deepEqual(calls.map(c => [c.method, c.url]), [
    ['POST', base+'storyboard'], ['POST', base+'continuity'],
  ])
  for (const [i, payload] of [brief, finding].entries()) {
    assert.equal(calls[i].body.request_id, payload.request_id)
    assert.equal(calls[i].body.review_key, review_key)
    assert.equal(calls[i].body.project, undefined)
  }
})
