// Read only. Invoked with a disposable loopback Studio and the browser's report.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'

const port = process.env.PICTAL_PORT
assert.ok(process.env.FILM_TEST_SOCKET && Number(port)>1024 && port !== '8777')
const env = {PICTAL_PORT:port}
const api = JSON.parse(readFileSync(0,'utf8'))
assert.equal(api.allowed,false)
assert.equal(api.items.length,3)
assert.ok(api.items.every(r => r.state==='ready' && r.media.link.source==='offline_result'))
const script = name => fileURLToPath(new URL(name,import.meta.url))
const rehearsal = api.view === 'rehearsal'
if (rehearsal) assert.ok(api.synthetic && !api.network && api.submissions === 0)
const cli = execFileSync(process.execPath,[script('pictal.mjs'),rehearsal ? 'pilot-rehearsal' : 'pilot-videos'],{env,encoding:'utf8',timeout:12000})
assert.deepEqual(JSON.parse(cli),api)
const client = new Client({name:'offline-result-check',version:'1.0.0'})
try {
  await client.connect(new StdioClientTransport({command:process.execPath,args:[script('mcp.mjs')],env}))
  const response = await client.callTool({name:rehearsal ? 'pictal_pilot_rehearsal' : 'pictal_pilot_videos',arguments:{}})
  assert.equal(response.isError,false)
  assert.deepEqual(response.structuredContent,api)
} finally {
  await client.close()
}
