// Model-free acceptance driver. One new MCP process per run, disposable local port only.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'

const port = process.env.PICTAL_PORT
assert(/^[1-9]\d{3,4}$/.test(port) && Number(port) > 1024 && Number(port) <= 65535 && port !== '8777')
assert(process.env.FILM_TEST_SOCKET)
const mode = process.argv[2]
assert(['read', 'save', 'paused'].includes(mode))
const client = new Client({name:'pictal-fixture', version:'1'})
const path = fileURLToPath(new URL('./mcp.mjs', import.meta.url))
const args = [path,'--desktop', ...(mode === 'read' ? [] : ['--allow-proposals'])]
const env = {PICTAL_PORT:port, PICTAL_DESKTOP_PAUSED:mode === 'paused' ? '1':'0'}
try {
  await client.connect(new StdioClientTransport({command:process.execPath, args, env}))
  const tools = (await client.listTools()).tools
  const context = 'pictal_desktop_context'
  const write = 'pictal_propose_correction'
  assert.deepEqual(tools.map(t=>t.name), mode==='save' ? [context,write] : [context])
  assert(tools[0].annotations.readOnlyHint)
  if (mode==='save') assert.equal(tools[1].annotations.readOnlyHint, false)
  const call = async (name, input) => (await client.callTool({name, arguments:input})).structuredContent
  for (const name of ['pictal_save_brief','pictal_rules','pictal_productions','pictal_repair_plans',
    'pictal_record_repair','pictal_add_finding','pictal_routes','approve','generate_video','clip_make']) {
    assert.equal((await call(name,{})).error,'TOOL_UNAVAILABLE')
  }
  assert.equal((await call(context,{project:'other'})).error,'INVALID_INPUT')
  const view = await call(context,{})
  assert(view.synthetic && view.allowed === false && view.paid_fallback === false && view.native_inference === false)
  let result = view
  if (mode==='save') {
    let data=''
    for await (const part of process.stdin) data+=part
    const proposal=JSON.parse(data)
    assert.equal((await call(write,{...proposal,approved:true})).error,'INVALID_INPUT')
    result=await call(write,proposal)
  } else {
    assert.equal(view.proposals_enabled,false)
    assert.equal((await call(write,{})).error,'TOOL_UNAVAILABLE')
  }
  process.stdout.write(JSON.stringify(result))
} finally { await client.close() }
