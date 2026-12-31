// Started only by backend.tests.test_studio with a fresh synthetic catalog and loopback server.
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import { validDraft } from './studio.mjs'

const project=process.env.PICTAL_TEST_PROJECT
const port=process.env.PICTAL_PORT
assert.match(project ?? '', /^[a-f0-9]{32}$/)
assert.ok(process.env.FILM_TEST_SOCKET && Number(port)>1024 && port!=='8777')
const env={PICTAL_PORT:port}
const script=name=>fileURLToPath(new URL(name,import.meta.url))
const scope={project,work:'w'}
function cli(args,data,expected=0) {
  const result=spawnSync(process.execPath,[script('pictal.mjs'),...args],{
    env,input:data ? JSON.stringify(data) : '',encoding:'utf8',timeout:12000})
  assert.equal(result.status,expected)
  return JSON.parse(expected ? result.stderr : result.stdout)
}
const client=new Client({name:'fixture',version:'1.0.0'})
const transport=new StdioClientTransport({command:process.execPath,args:[script('mcp.mjs'),'--allow-local-writes'],env})
async function call(name,args={}) {
  const result=await client.callTool({name:'pictal_'+name,arguments:args})
  assert.equal(result.isError,false)
  assert.equal(result.structuredContent.allowed,false)
  return result.structuredContent
}
try {
  await client.connect(transport)
  const catalog=await call('productions')
  assert.deepEqual(catalog,cli(['productions']))
  const p=catalog.projects.find(p=>p.id===project)
  assert.equal(p.title,'Example')
  const edit=p.works[0].edits[0]
  const pin={...scope,clip:edit.id,review_key:edit.review_key}
  const params=['--project',project,'--work','w']
  const repairs=await call('repair_plans')
  assert.deepEqual(repairs,cli(['repair-plans']))
  assert.equal(repairs.submissions,0)
  assert.equal(repairs.network,false)
  const takes=await call('takes',scope)
  assert.deepEqual(takes,cli(['takes',...params]))
  for (const name of ['rules','routes']) assert.deepEqual(await call(name),cli([name]))
  const pilot=await call('routes',{view:'pilot'})
  assert.deepEqual(pilot,cli(['routes','--view','pilot']))
  assert.equal(pilot.items.length,5)
  assert.equal(pilot.items.filter(item=>item.status==='offline_fixture').length,4)
  assert.equal(pilot.aligned_references_verified,false)
  assert.ok(pilot.items.every(item=>item.allowed===false))
  const draft=await call('routes',{view:'draft'})
  assert.deepEqual(draft,cli(['routes','--view','draft']))
  assert.deepEqual(draft.variants.map(v=>v.provider),['higgsfield','brioi','loopling'])
  assert.ok(draft.variants.every(v=>v.live_estimate_usd===null && v.allowed===false))
  assert.equal(validDraft(draft),true)
  const videos=await call('pilot_videos')
  assert.deepEqual(videos,cli(['pilot-videos']))
  assert.equal(videos.pilot_id,draft.pilot_id)
  assert.equal(videos.submission,'unavailable')
  assert.ok(videos.items.every(v=>v.state==='unavailable' && v.media===null))
  const access=await call('routes',{view:'access'})
  assert.deepEqual(access,cli(['routes','--view','access']))
  assert.equal(access.pilot_id,draft.pilot_id)
  assert.equal(access.state,'unavailable')
  assert.equal(access.network,false)
  assert.ok(access.items.every(v=>v.price_usd===null && v.access==='unverified' && v.allowed===false))
  for (const change of [
    d=>{d.variants.pop()}, d=>{d.variants[1].provider='loopling'}, d=>{d.variants[0].mode='paid'},
    d=>{d.variants[0].request.payload.params.use_credits=true},
    d=>{d.variants[0].request.payload.params.continue_usage_limit=true},
    d=>{d.variants[1].request.payload.ref=[]}, d=>{d.variants[2].request.operation='https://example.invalid'},
    d=>{d.variants[2].live_estimate_usd='0'}, d=>{d.variants[1].request_sha256='a'.repeat(64)},
    d=>{d.auto_retry=true}, d=>{d.allowed=true}, d=>{d.blockers=[]}, d=>{d.pilot_id='e'.repeat(64)},
  ]) {
    const invalid=structuredClone(draft)
    change(invalid)
    assert.equal(validDraft(invalid),false)
  }
  assert.deepEqual(await call('comparisons',scope),cli(['comparisons',...params]))
  const change={...pin,request_id:randomUUID(),frame:4,base_version:0,intent:'Hold position',
    entry:'',exit:'Look left',camera:'',lighting:'',continuity:'',
    take_id:takes.items[0].id,take_key:takes.items[0].take_key}
  const v1=cli(['save-brief','--allow-local-writes'],change)
  assert.equal(v1.version,1)
  assert.deepEqual(await call('save_brief',change),v1)
  assert.equal(cli(['save-brief','--allow-local-writes'],{...change,request_id:randomUUID()},1).error,'CONFLICT')
  const note={...pin,request_id:randomUUID(),cut_frame:6,severity:'blocker',owner:'Editor',observation:'Eyeline'}
  const finding=await call('add_finding',note)
  assert.deepEqual(finding,cli(['add-finding','--allow-local-writes'],note))
  const report=await call('shot_checks',scope)
  assert.deepEqual(report,cli(['shot-checks',...params]))
  const checks=report.projects[0].works[0].edits[0].checks
  assert.equal(checks.blockers,1)
  assert.equal(checks.verified_references,1)
  const details=await call('shot_detail',pin)
  assert.deepEqual(details,cli(['shot-detail',...params,'--clip',pin.clip,'--review-key',pin.review_key]))
  assert.equal(details.shots[1].incoming.open,1)
} finally {
  await client.close()
}
