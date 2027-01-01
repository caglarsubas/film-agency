import assert from 'node:assert/strict'
import { createHash, randomUUID } from 'node:crypto'
import { canonicalDraft } from './studio.mjs'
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
const repairPath = '/api/v1/repair-plans'
const repairScope = {project:'demo',work:'s1'}
const edit = {...repairScope,title:'Sample edit',revision:'v1',clip:'v1',review_key,fps:24,frames:30}
const repairIndex = {version:1,allowed:false,network:false,submissions:0,works:[edit]}
const feedback = {...repairScope,plan:'p1',key:'b'.repeat(64),request_id:randomUUID(),base_version:0,kind:'feedback',
  frame:9,note:'Reaction precedes the speaker',route:'alternate'}
const recheck = {...repairScope,plan:feedback.plan,key:feedback.key,request_id:randomUUID(),base_version:1,
  kind:'recheck',frame:9,note:'Reaction now follows the speaker',take_id:'alt',take_key:'c'.repeat(64),
  take_frame:7,outcome:'improved',adjacent:true,preserved:true}
const emptyCollection = {allowed:false, checked_at:0, providers:[], items:[]}
const videos = {view:'videos', version:1, pilot_id:'a'.repeat(64), allowed:false,
  work:'demo-D01-S04', plan:'PILOT480', revision:'v2', seconds:5, height:480, aspect:'16:9',
  submission:'available', items:[
    {provider:'higgsfield', model:'Seedance 2.5', take:'T01', state:'empty', media:null},
    {provider:'brioi', model:'HappyWan', take:'T02', state:'ready',
      media:{key:'b'.repeat(64),width:854,height:480,frames:120,fps:24}},
    {provider:'loopling', model:'Kling 4.5', take:'T03', state:'empty', media:null},
  ]}
const brief = {...scope, request_id: randomUUID(), frame: 0, base_version: 0, intent: synthetic,
  entry: '', exit: '', camera: '', lighting: '', continuity: ''}
const finding = {...scope, request_id: randomUUID(), cut_frame: 14, severity: 'major',
  observation: synthetic, owner: 'Reviewer'}

// Start a real MCP client and stdio subprocess against a disposable loopback HTTP fixture.
async function fixture(t, write = false) {
  const calls = []
  const accessReports = [], preparationReports = [], repairs = []
  const videoReports = [], drafts = [], collections = []
  const server = createServer(async (req, res) => {
    let payload = ''
    for await (const chunk of req) payload += chunk
    const body = payload ? JSON.parse(payload) : {}
    calls.push({method: req.method, url: req.url, body, session: req.headers['x-session-id']})
    res.setHeader('content-type', 'application/json')
    if (req.url === '/api/routes?view=access') return res.end(JSON.stringify(accessReports.shift()))
    if (req.url === '/api/routes?view=preparation') return res.end(JSON.stringify(preparationReports.shift()))
    if (req.url === '/api/routes?view=draft' && drafts.length) return res.end(JSON.stringify(drafts.shift()))
    const pathname = req.url.split('?')[0]
    if (pathname===repairPath) return res.end(JSON.stringify(repairs.shift() ?? repairIndex))
    const data = new Map([
      ['/api/v1/productions', report],
      ['/api/v1/shot-checks', report],
      [base+'storyboard/preflight', {allowed: false, review_key, panel: 'unchecked', shots: []}],
      ['/api/v1/comparisons', {version: 1, allowed: false, items: []}],
      ['/api/v1/takes', {version: 1, allowed: false, items: [], next_offset: null}],
      ['/api/collected', pathname === '/api/collected' && collections.length ? collections.shift() : emptyCollection],
      ['/api/pilot/rehearsal', pathname === '/api/pilot/rehearsal' && videoReports.length ? videoReports.shift() : videos],
      ['/api/pilot/videos', pathname === '/api/pilot/videos' && videoReports.length ? videoReports.shift() : videos],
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
  return {tools: (await client.listTools()).tools, calls, call, accessReports, preparationReports, repairs, videoReports, drafts, collections}
}

test('stdio lists only bounded reads by default and forwards them to the local service', async t => {
  const {tools, calls, call} = await fixture(t)
  const names = ['productions', 'shot_checks', 'shot_detail', 'repair_plans', 'rules', 'comparisons', 'routes', 'takes', 'pilot_videos', 'pilot_rehearsal', 'collected']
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
  assert.deepEqual(await call('repair_plans'),repairIndex)
  assert.equal(calls.at(-1).url,repairPath)
  await call('rules', {id: '1.9'})
  await call('comparisons', {project, work})
  await call('routes')
  await call('takes', {project, work, provider: 'brioi', offset: 4, limit: 1})
  const takeFilters = new URL(calls.at(-1).url, 'http://127.0.0.1').searchParams
  assert.equal(takeFilters.get('provider'), 'brioi')
  assert.equal(takeFilters.get('offset'), '4')
  assert.equal(takeFilters.get('limit'), '1')
  assert.deepEqual(await call('pilot_videos'), videos)
  assert.equal(calls.at(-1).url, '/api/pilot/videos')
  assert.deepEqual(calls.at(-1).body, {})
  assert.deepEqual(await call('pilot_rehearsal', {}, true), {allowed:false,error:'INVALID_RESPONSE'})
  assert.equal(calls.at(-1).url, '/api/pilot/rehearsal')
  assert.deepEqual(await call('collected'), emptyCollection)
  assert.equal(calls.at(-1).url, '/api/collected')
  assert.deepEqual(calls.at(-1).body, {})
  assert.equal(calls.length, names.length)
  assert.ok(calls.every(c => c.method === 'GET' && c.session))
})

test('collected reads saved matches and rejects private fields at every depth', async t => {
  const {call, calls, collections} = await fixture(t)
  const providers = ['higgsfield','brioi','loopling'].map((provider,i) => ({
    provider, status:['complete','known_only','partial'][i], seen:1, archived:1, failed:0
  }))
  const candidate = {project:'demo',work:'s1',plan:'P01'}
  const item = {id:'result-'+'d'.repeat(24), provider:'loopling', model:'Kling 4.5', created:0,
    status:'review', reason:'prompt_only', project:null, work:null, clip:null, plan:null, take:null,
    playable:true, candidates:[candidate]}
  const data = {allowed:false, checked_at:1780000000, providers, items:[item]}
  const invalid = [{...data, prompt:synthetic}, {...data,providers:[{...providers[0],account:synthetic},...providers.slice(1)]},
    {...data,items:[{...item, job_id:synthetic}]}, {...data,items:[{...item,candidates:[{...candidate,url:synthetic}]}]}]
  collections.push(data,...invalid)
  assert.deepEqual(await call('collected'),data)
  for (const _ of invalid) assert.deepEqual(await call('collected',{},true),{allowed:false,error:'INVALID_RESPONSE'})
  assert.equal(calls.length, 1+invalid.length)
  assert.ok(calls.every(c=>c.method==='GET' && c.session && c.url==='/api/collected' && !Object.keys(c.body).length))
})

test('stdio returns only matched link hashes and rejects a different provider request', async t => {
  const {call, calls, videoReports, drafts} = await fixture(t)
  const draft = canonicalDraft(synthetic)
  const matched = structuredClone(videos)
  matched.pilot_id = draft.pilot_id
  matched.items[0].state = 'pending'
  matched.items[1].media.link = {
    source:'offline_result', prompt_sha256:createHash('sha256').update(synthetic).digest('hex'),
    request_sha256:draft.variants[1].request_sha256,
  }
  const wrong = structuredClone(matched)
  wrong.items[1].media.link.request_sha256 = draft.variants[0].request_sha256
  drafts.push(draft, draft)
  videoReports.push(matched, wrong)
  assert.deepEqual(await call('pilot_videos'), matched)
  assert.deepEqual(await call('pilot_videos', {}, true), {allowed:false,error:'INVALID_RESPONSE'})
  assert.deepEqual(calls.map(c=>c.url), ['/api/pilot/videos','/api/routes?view=draft',
                                        '/api/pilot/videos','/api/routes?view=draft'])
  assert.ok(calls.every(c=>c.method==='GET' && c.session))
})

test('invalid scope, unknown fields, and disabled writes stay off the wire', async t => {
  const {calls, call} = await fixture(t)
  for (const [name, args] of [
    ['shot_checks', {clip: 'a'}], ['shot_checks', {work: 'a'}], ['productions', {unexpected: synthetic}],
    ['shot_detail', {...scope, review_key: 'incomplete'}], ['takes', {project: 'demo', work: 's1', limit: 101}],
    ['routes', {view: 'live'}], ['routes', {view: 'pilot', allowed: true}],
    ['routes', {view: 'draft', prompt: synthetic}], ['routes', {view: 'draft', use_credits: true}],
    ['routes', {view: 'access', refresh: true}], ['routes', {view: 'access', provider: 'brioi'}],
    ['routes', {view: 'access', allowed: true}], ['routes', {view: 'access', prompt: synthetic}],
    ['routes', {view: 'preparation', refresh: true}], ['routes', {view: 'preparation', approve: true}],
    ['collected', {refresh:true}], ['collected', {provider:'brioi'}],
    ['pilot_rehearsal', {live:true}], ['pilot_rehearsal', {provider:'brioi'}],
    ['pilot_videos', {provider: 'brioi'}], ['pilot_videos', {file: synthetic}],
    ['repair_plans',{work:'s1'}],['repair_plans',{project:'demo'}],['repair_plans',scope],
    ['record_repair', feedback],['record_repair', recheck],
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

test('preparation keeps human review separate and drops expired claims on read-only MCP', async t => {
  const {tools, call, calls, preparationReports, drafts}=await fixture(t)
  const routes=tools.find(tool=>tool.name==='pictal_routes')
  assert.ok(routes.inputSchema.properties.view.enum.includes('preparation'))
  const draft=canonicalDraft(synthetic)
  const items=draft.variants.map(({provider,model,request_sha256},i)=>({
    provider,model,request_sha256,access:'unverified',quote:'unverified',price_usd:null,
    required_headroom_usd:null,limit:i?'unverified':'not_applicable'}))
  const empty={version:1,view:'preparation',pilot_id:draft.pilot_id,state:'unavailable',
    work:'demo-D01-S04',plan:'PILOT480',revision:'v2',allowed:false,network:false,submissions:0,
    checked_at:null,max_live_spend_usd:'0',review:'unverified',release:'unverified',
    items,total_usd:null,headroom_usd:null}
  const stamp=offset=>new Date(Date.now()+offset).toISOString().slice(0,19)+'+00:00'
  const stale={...empty,state:'stale',checked_at:stamp(-900000),review:'awaiting_human_review'}
  const partial={...empty,state:'fresh',checked_at:stamp(0),items:[
    {...items[0],access:'unlimited',quote:'zero_credit_quote'}, {...items[1],access:'model_list'},
    {...items[2],access:'catalog_key',quote:'account_rate',price_usd:'0.1475',required_headroom_usd:'0.15'}]}
  const complete={...partial,items:[partial.items[0],{...partial.items[1],quote:'public_estimate',
    price_usd:'0.08325',required_headroom_usd:'0.09',limit:'insufficient'},partial.items[2]],
    total_usd:'0.23075',headroom_usd:'0.24'}
  const args={view:'preparation'}
  for (const data of [empty,stale,partial,complete]) {
    preparationReports.push(data)
    drafts.push(draft)
    assert.deepEqual(await call('routes',args),data)
  }
  for (const data of [{...empty,items:partial.items},{...stale,items:partial.items},
      {...empty,checked_at:partial.checked_at},{...stale,checked_at:partial.checked_at},
      {...complete,checked_at:stale.checked_at},{...complete,checked_at:stamp(60000)},
      {...complete,checked_at:new Date().toISOString()},{...partial,total_usd:'0.1475',headroom_usd:'0.15'},
      {...partial,details:synthetic},{...complete,items:[...complete.items,items[2]]},
      {...stale,pilot_id:'a'.repeat(64)}]) {
    preparationReports.push(data)
    drafts.push(draft)
    assert.deepEqual(await call('routes',args,true),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.ok(calls.every((c,i)=>c.session && c.method==='GET' &&
    c.url===(i%2 ? '/api/routes?view=draft' : '/api/routes?view=preparation')))
  assert.equal(drafts.length+preparationReports.length,0)
})

test('access checks the pilot binding and retains only verified quota blockers', async t => {
  const {call, calls, accessReports, drafts}=await fixture(t)
  const draft=canonicalDraft(synthetic)
  const now=new Date().toISOString().slice(0,19)+'+00:00'
  const items=videos.items.map(({provider,model},i)=>({provider,model,allowed:false,catalog:'listed',
    access:i===2?'authenticated':'verified',price_usd:i?'0.20':null,
    price_scope:i?'account_rate':'unknown',reason:i?'account_rate':'unlimited_covered'}))
  const report={view:'access',version:1,allowed:false,network:false,max_live_spend_usd:'0',
    state:'fresh',checked_at:now,pilot_id:draft.pilot_id,items,cap_blocked:['loopling']}
  accessReports.push(report,report)
  drafts.push(draft,canonicalDraft('Another plan.'))
  assert.deepEqual(await call('routes',{view:'access'}),report)
  assert.deepEqual(await call('routes',{view:'access'},true),{allowed:false,error:'INVALID_RESPONSE'})
  assert.deepEqual(calls.map(c=>c.url),['/api/routes?view=access','/api/routes?view=draft',
                                       '/api/routes?view=access','/api/routes?view=draft'])
})

test('access keeps unavailable and stale results closed without sending a refresh', async t => {
  const {tools, calls, call, accessReports} = await fixture(t)
  const routes = tools.find(tool => tool.name === 'pictal_routes')
  assert.ok(routes.inputSchema.properties.view.enum.includes('access'))
  const items = [['higgsfield','Seedance 2.5'], ['brioi','HappyWan'], ['loopling','Kling 4.5']]
    .map(([provider, model]) => ({provider, model, access:'unverified', catalog:'unknown', price_usd:null,
      price_scope:'unknown', reason:'unavailable', allowed:false}))
  const empty = {version:1, view:'access', pilot_id:'c'.repeat(64), state:'unavailable', checked_at:null,
    network:false, allowed:false, max_live_spend_usd:'0', items}
  const stale = {...empty, state:'stale', checked_at:new Date(Date.now()-16*60000).toISOString().slice(0,19)+'+00:00'}
  const args = {view:'access'}
  for (const data of [empty, stale]) {
    accessReports.push(data)
    assert.deepEqual(await call('routes', args), data)
  }
  assert.equal(calls.length, 2)
  const invalid = [
    {...empty, items:items.slice(1)}, {...empty, state:'fresh'}, {...empty, network:true},
    {...stale, items:[{...items[0], access:'verified', catalog:'listed', reason:'unlimited_covered'}, ...items.slice(1)]},
    {...stale, items:[items[0], {...items[1], price_usd:'0.02', price_scope:'public'}, items[2]]},
    {...empty, items:[{...items[0], note:synthetic}, ...items.slice(1)]},
  ]
  for (const data of invalid) {
    accessReports.push(data)
    assert.deepEqual(await call('routes', args, true), {allowed:false, error:'INVALID_RESPONSE'})
  }
  assert.equal(calls.length, 2 + invalid.length)
  assert.ok(calls.every(c => c.session && c.method === 'GET' && c.url === '/api/routes?view=access'))
  assert.ok(calls.every(c => Object.keys(c.body).length === 0))
  assert.equal(accessReports.length, 0)
})

test('explicit local writes require exact scope and valid payloads and return receipts', async t => {
  const {tools, calls, call} = await fixture(t, true)
  const mutations = tools.filter(tool => !tool.annotations.readOnlyHint)
  assert.deepEqual(mutations.map(tool => tool.name).sort(), ['pictal_add_finding', 'pictal_record_repair', 'pictal_save_brief'])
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

test('private repair lessons require an exact work and a consistent frame history',async t=>{
  const {call, calls, repairs}=await fixture(t)
  const lesson={id:'timing',title:'Reaction',source:'Prior cut',feedback:'Smile too early',
    fix:'Retimed',outcome:'Rechecked',rule:'Check order',number:null}
  const take={id:recheck.take_id,title:'Reaction B',take_key:recheck.take_key,frames:18,fps:24}
  const first={version:1,kind:'feedback',frame:9,note:feedback.note,route:feedback.route,outcome:null,
    take_id:null,take_frame:null,adjacent:null,preserved:null}
  const second={version:2,kind:'recheck',frame:9,note:recheck.note,route:null,outcome:'improved',
    take_id:take.id,take_frame:7,adjacent:true,preserved:true}
  const plan={id:feedback.plan,key:feedback.key,title:'Reaction A',start:8,end_exclusive:15,marker:8,
    reference:null,focus:'Eyes',route:'alternate',reason:'Early cue',preserve:'Blocking',
    change:'Delay reaction',check:'Compare both cuts',lesson_ids:[lesson.id],candidate_ids:[],
    state:'improved',version:2,events:[first,second],prompt_delta:null}
  const report={...repairIndex,lessons:[lesson],plans:[plan],takes:[take]}
  const invalid=[
    {...report,network:true},{...report,allowed:true},{...report,submissions:1},
    {...report,works:[{...edit,work:'s2'}]},{...report,works:[edit,edit]},
    {...report,lessons:[{...lesson,url:synthetic}]},{...report,takes:[{...take,provider_key:synthetic}]},
    ...[{state:'approved'},{version:3},{key:'wrong'},{end_exclusive:31},{lesson_ids:['other']},
      {candidate_ids:['other']},{candidate_ids:[take.id]},{reference:take.id},{events:[{...first,frame:15},second]},
      {events:[first,{...second,take_frame:18}]},{events:[first,{...second,adjacent:false}]},
      {events:[first,{...second,preserved:false}]},{events:[second,first]},{events:[first,{...second,extra:synthetic}]}]
      .map(patch=>({...report,plans:[{...plan,...patch}]})),
  ]
  repairs.push(report,report,...invalid)
  assert.deepEqual(await call('repair_plans',{},true),{allowed:false,error:'INVALID_RESPONSE'})
  assert.deepEqual(await call('repair_plans',repairScope),report)
  for (const _ of invalid) assert.deepEqual(await call('repair_plans',repairScope,true),
    {allowed:false,error:'INVALID_RESPONSE'})
  assert.equal(calls.length,invalid.length+2)
  assert.ok(calls.slice(1).every(c=>c.url===repairPath+'?project=demo&work=s1' && c.method==='GET' && c.session))
})

test('mapped repairs keep brief and guide clocks separate and isolate previous editions',async t=>{
  const {call,repairs}=await fixture(t)
  const shot={code:'A_1',start:0,end_exclusive:3,action:'Enter.'}
  const next={...shot,code:'A-2',start:3,end_exclusive:6,action:'Pause.'}
  const assessment={result:'aligned',expected:'Wait',observed:'Waits',next_step:'Keep',points:[7,8,14,29]}
  const brief={key:'e'.repeat(64),revision:edit.revision,attempt:2,fps:30,frames:6,shots:[shot,next],assessment}
  const take={id:recheck.take_id,title:'Reply',take_key:recheck.take_key,frames:18,fps:24}
  const first={version:1,kind:'feedback',frame:8,note:feedback.note,route:'regenerate',outcome:null,
    take_id:null,take_frame:null,adjacent:null,preserved:null,earlier:true}
  const second={version:2,kind:'recheck',frame:9,note:recheck.note,route:null,outcome:'improved',
    take_id:take.id,take_frame:7,adjacent:true,preserved:true,earlier:true}
  const current={version:3,kind:'feedback',frame:9,note:'Check the pause.',route:'inspect',outcome:null,
    take_id:null,take_frame:null,adjacent:null,preserved:null}
  const plan={id:'p1',key:feedback.key,title:'Cue',start:8,end_exclusive:15,marker:8,reference:null,
    focus:'Beat',route:'inspect',review_only:true,reason:'Review',preserve:'Timing',change:'None',check:'Pause',
    lesson_ids:[],candidate_ids:[],state:'planned',version:2,events:[first,second],prompt_delta:null,brief}
  const report=patch=>({...repairIndex,lessons:[],takes:[take],plans:[{...plan,...patch}]})
  const history=[first,second,{...first,version:3},{...first,version:4}]
  const source={id:take.id,source:'take',source_key:take.take_key,title:take.title,shot:shot.code,
    guide_frame:8,frames:take.frames,fps:take.fps,start:16,end_exclusive:18,cue:16,use:'partial',
    finding:'A short pause.',next_step:'Check the exit.',fit:'short'}
  const cut={...source,id:'previous',source:'cut',source_key:'d'.repeat(64),fps:30,start:15,cue:17,use:'timing',fit:'exact'}
  const prior={...cut,id:'result-'+'a'.repeat(24),source:'historical',source_key:'f'.repeat(64),guide_frame:14,shot:next.code,
    start:14,use:'reference',fit:'long'}
  const rehearsal={...cut,id:'result-'+'b'.repeat(24),source:'rehearsal',source_key:'1'.repeat(64),use:'exclude'}
  const valid=[
    {},{state:'stale'},{brief:{...brief,assessment:null},review_only:false},
    {coverage:[source,cut,prior,rehearsal]},
    {coverage:[source],events:[first,second].map(({earlier,...entry})=>entry),state:'improved'},
    ...['decision','partial','different'].map(result=>({brief:{...brief,assessment:{...assessment,result}}})),
    {brief:{...brief,assessment:{...assessment,result:'different'}},review_only:false},
    {events:[first,second,current],version:3,state:'feedback'},
    {events:history,version:4},{events:[...history,{...current,version:5}],version:5,state:'feedback'},
  ]
  for (const patch of valid) {
    repairs.push(report(patch))
    assert.deepEqual(await call('repair_plans',repairScope),report(patch))
  }
  const invalid=[
    {review_only:false},{state:'improved'},{candidate_ids:[take.id]},{version:0},{brief:undefined},
    {coverage:[]},{coverage:[source,source]},{coverage:[source],state:'stale'},
    {coverage:[cut],brief:{...brief,assessment:null}},{coverage:[cut],brief:undefined,events:[],version:0},
    {coverage:[source],events:[],version:0},{coverage:[source],events:[],version:0,candidate_ids:[take.id]},
    {coverage:Array.from({length:17},(_,i)=>({...cut,id:'edit-'+i}))},
    ...[{id:'absent'},{source_key:'c'.repeat(63)},{source_key:'f'.repeat(64)},{frames:19},{fps:23},
      {shot:'missing'},{guide_frame:9},{guide_frame:7},{title:' '},{finding:' '},{next_step:'x'.repeat(601)},
      {fit:'exact'},{use:'approved'},{source:'provider'},{url:synthetic}]
      .map(patch=>({coverage:[{...source,...patch}]})),
    ...[{id:edit.clip},{id:take.id},{source_key:edit.review_key},{start:-1},{start:18},{cue:14},{cue:18},{end_exclusive:19},{frames:0},
      {fps:0},{fps:1001,fit:'short'},{source:'historical'},{source:'rehearsal',id:'result-'+'f'.repeat(23)}]
      .map(patch=>({coverage:[{...cut,...patch}]})),
    {events:[first,second,current,{...first,version:4}],version:4},
    {events:[first,{...second,earlier:false}]},{events:[first,{...second,earlier:undefined}],state:'improved'},
    {events:[...history,{...second,earlier:undefined,version:5}],version:5,state:'improved'},
    {events:[first,second,current,{...second,version:4,earlier:undefined}],version:4,state:'improved'},
    {brief:{...brief,assessment:null},review_only:false,route:'regenerate',prompt_delta:'Old proposal'},
    ...['partial','decision'].map(result=>({brief:{...brief,assessment:{...assessment,result}},review_only:false})),
    ...[{key:'invalid'},{attempt:0},{attempt:1.2},{fps:0},{fps:1001},{frames:0},{revision:'v0'},{shots:[]},
      {shots:[next,shot]},{shots:[shot,{...next,code:shot.code}]},{shots:[{...shot,code:'A/B'}]},
      {shots:[{...shot,code:'a'.repeat(33)}]},{shots:[shot,{...next,start:2}]},{shots:[{...shot,start:-1}]},
      {shots:[{...shot,start:3}]},{shots:[{...next,end_exclusive:7}]},
      ...[[],[7,15],[7,8,30],[8,8],[9,8],[-1,8],[8.5],Array.from({length:17},(_,i)=>i)]
        .map(points=>({assessment:{...assessment,points}})),
      {assessment:{...assessment,result:'approved'}},{assessment:{...assessment,url:synthetic}}]
      .map(patch=>({brief:{...brief,...patch}})),
  ]
  for (const patch of invalid) {
    repairs.push(report(patch))
    assert.deepEqual(await call('repair_plans',repairScope,true),{allowed:false,error:'INVALID_RESPONSE'})
  }
  const unavailable={...report({}),coverage_unavailable:true}
  repairs.push(unavailable,{...unavailable,coverage_unavailable:false},
    {...unavailable,plans:[plan,{...plan,id:'other',coverage:[cut]}]})
  assert.deepEqual(await call('repair_plans',repairScope),unavailable)
  for (let i=0;i<2;i++) assert.deepEqual(await call('repair_plans',repairScope,true),
    {allowed:false,error:'INVALID_RESPONSE'})
})

function correctionFixture() {
  const lessons=[{id:'grip',title:'Grip',source:'Earlier scene',feedback:'Sliding.',
    fix:'Hold contact.',outcome:'Steady.',rule:'Check support.',number:null}]
  const shot={code:'A',start:0,end_exclusive:4,action:'Move the cup.'}
  const assessment={result:'partial',expected:'Move once.',observed:'Two moves.',next_step:'Compare.',points:[6]}
  const brief={key:'e'.repeat(64),revision:edit.revision,attempt:2,fps:24,frames:4,shots:[shot],assessment}
  const plan={id:'early',key:feedback.key,title:'Cup',start:5,end_exclusive:9,marker:5,reference:null,
    focus:'Grip',route:'inspect',review_only:true,reason:'Contact',preserve:'Angle',change:'Grip',check:'Joins',
    lesson_ids:['grip'],candidate_ids:[],state:'planned',version:0,events:[],prompt_delta:null,brief}
  const cut={id:'previous',source:'cut',source_key:'d'.repeat(64),title:'Old view',shot:shot.code,
    guide_frame:10,frames:60,fps:24,start:42,end_exclusive:46,cue:43,use:'partial',
    finding:'Correct grip.',next_step:'Check placement.',fit:'exact'}
  const other={...plan,id:'late',start:9,end_exclusive:14,marker:9,coverage:[cut],
    brief:{...brief,assessment:{...assessment,points:[10]}}}
  const guide={card:plan.id,clip:edit.clip,frame:4,purpose:'context',note:'Previous cut.'}
  const archive={card:other.id,clip:cut.id,frame:45,purpose:'keep',note:'Hold here.'}
  const checks=Object.entries({action:'direction',continuity:'continuity',timing:'editing',joins:'qc'})
    .map(([kind,owner])=>({kind,owner,observation:'Guide shows two moves.',test:'Check '+kind,status:'unchecked'}))
  const probe='Rehearse one continuous lift.'
  const variants=canonicalDraft(probe).variants.map(({provider,model,request_sha256})=>({provider,model,request_sha256}))
  const study={key:'f'.repeat(64),shot:shot.code,mode:'study',prompt:'Use the same grip throughout.',
    probe,rationale:'Keep the angle.',references:[guide,archive],checks,variants}
  const preserve={...study,mode:'preserve',probe:null,variants:[]}
  const decision={...preserve,mode:'decision'}
  const held={...brief,assessment:{...assessment,result:'decision'}}
  const report=(patch={},second=other)=>({...repairIndex,lessons,takes:[],plans:[{...plan,correction:study,...patch},second]})
  return {lessons,assessment,brief,plan,cut,other,guide,archive,checks,probe,variants,study,preserve,decision,held,report}
}

test('offline correction studies bind the guide, archive excerpts, checks and three text previews',async t=>{
  const {call,calls,repairs}=await fixture(t)
  const {lessons,assessment,brief,plan,cut,other,guide,archive,checks,probe,variants,study,preserve,decision,held,report}=correctionFixture()
  const unavailable={...repairIndex,lessons,takes:[],plans:[plan],corrections_unavailable:true}
  const guideOnly={...study,references:[guide,{...guide,frame:6}]}
  const valid=[report(),report({brief:{...brief,assessment:null}}),
    report({brief:held,correction:decision}),report({correction:preserve}),
    report({correction:{...study,references:[guide,{...archive,purpose:'avoid'}]}},{...other,coverage:[{...cut,use:'exclude'}]}),
    report({correction:guideOnly}),unavailable]
  for(const data of valid) {
    repairs.push(data)
    assert.deepEqual(await call('repair_plans',repairScope),data)
  }
  const invalid=[
    {...report(),corrections_unavailable:true},{...report(),corrections_unavailable:false},
    {...report(),coverage_unavailable:true,plans:[{...plan,correction:guideOnly}]},
    report({brief:undefined}),report({state:'stale'}),report({brief:held}),report({brief:held,correction:preserve}),
    report({lesson_ids:[]}),report({},{...other,lesson_ids:[]}),
    report({brief:{...brief,assessment:{...assessment,result:'aligned'}}}),
    report({},{...other,correction:{...study,references:[{...guide,card:other.id},archive]}}),
    ...['exclude','timing'].map(use=>report({},{...other,coverage:[{...cut,use}]})),
    ...[{key:'invalid'},{shot:'B'},{mode:'approve'},{prompt:' '},{prompt:'x'.repeat(2001)},{probe:null},
      {probe:study.prompt},{probe:'Change the lift.'},{probe:'x'.repeat(2001)},{rationale:''},{secret:synthetic},
      {...decision,probe},{...preserve,variants},{variants:[]},{variants:variants.toReversed()},
      {variants:[variants[0],variants[0],variants[2]]},
      ...[{model:'Other'},{provider:'other'},{request_sha256:'0'.repeat(64)},{payload:synthetic}]
        .map(change=>({variants:[{...variants[0],...change},...variants.slice(1)]})),
      {checks:checks.slice(1)},{checks:[...checks,checks[0]]},
      ...checks.map((_,i)=>({checks:checks.map((c,j)=>i===j ? {...c,owner:checks[(i+1)%checks.length].owner} : c)})),
      ...[{kind:'timing',owner:'editing'},{owner:undefined},{owner:'unknown'},
        {observation:undefined},{observation:' '},{observation:'x'.repeat(601)},{test:' '},{status:'pass'},{result:synthetic}]
        .map(change=>({checks:[{...checks[0],...change},...checks.slice(1)]})),
      {references:[guide]},{references:[guide,{...guide,purpose:'keep'}]},
      {references:[archive,{...archive,frame:42}]},{references:[{...guide,frame:edit.frames},archive]},
      {references:[{...guide,card:other.id},archive]},
      {references:Array.from({length:13},(_,frame)=>({...guide,frame}))},
      ...[{card:'missing'},{card:plan.id},{clip:'unknown'},{purpose:'approve'},{frame:41},{frame:46},{note:''}]
        .map(change=>({references:[guide,{...archive,...change}]})),
    ].map(change=>report({correction:{...study,...change}})),
  ]
  for (const data of invalid) {
    repairs.push(data)
    assert.deepEqual(await call('repair_plans',repairScope,true),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.ok(calls.every(c=>c.method==='GET' && c.url===repairPath+'?project=demo&work=s1'))
})

test('agent reviews keep local evidence, revisions and director authority bound to the correction',async t=>{
  const {call,calls,repairs}=await fixture(t)
  const {study,brief,assessment,cut,held,preserve,decision,report}=correctionFixture()
  const round=(kind,samples,clip=edit.clip,start=5,end_exclusive=9)=>({kind,clip,start,end_exclusive,samples,
    critics:[
      {role:'direction',model:'qwen3-vl:8b-instruct',verdict:'issue',frame:samples[0],
        observation:'Grip slips.',fix:study.checks.find(c=>c.owner==='direction').test},
      {role:'continuity',model:'gemma3:4b',verdict:'uncertain',frame:samples[1],
        observation:'Handle obscured.',fix:study.checks.find(c=>c.owner==='continuity').test},
    ],sound:'Check dialogue.',light:'Check exposure.',red_cue:null,editing:'Pace matches.',qc:'Check both joins.'})
  const guide=round('guide',[5,7])
  const challenge=round('challenge',[6,8])
  const alternate=round('alternate',[42,45],cut.id,cut.start,cut.end_exclusive)
  const review={key:'1'.repeat(64),correction_key:study.key,route:'inspect',reason:'Inspect contact.',
    rounds:[guide,challenge],revision:null,variants:[],requires_director:true,allowed:false}
  const textPreview=revision=>({revision,variants:canonicalDraft(revision).variants
    .map(({provider,model,request_sha256})=>({provider,model,request_sha256}))})
  const revise={route:'revise',...textPreview('Lift the cup with fingers fixed on the handle.')}
  const different={review_only:false,brief:{...brief,assessment:{...assessment,result:'different'}}}
  const inspect=(change={},patch={})=>report({agent_review:{...review,...change},...patch})
  const revision=change=>inspect({...revise,...change},different)
  const coverage=[{...cut,guide_frame:6}]
  const compare=(change={},patch={})=>inspect({rounds:[guide,challenge,{...alternate,...change}]},{coverage,...patch})
  const cue={kind:'stability',state:'supported',frames:[5,8],note:'No visible jump.'}
  const flag={...cue,kind:'eyeline',state:'flag',note:'Looks away.'}
  const unknown={kind:'reaction',state:'uncertain',frames:[],note:'Face obscured.'}
  const contact={...flag,kind:'contact',note:'Check the grip.'}
  const measured=(signals,second=signals)=>({rounds:[{...guide,signals},{...challenge,signals:second}]})
  const valid=[inspect(),revision(),compare(),{...report(),agents_unavailable:true},
    inspect(measured([{...flag,kind:'approach'},{...flag,kind:'timing'},contact,{...cue,kind:'pull'},{...flag,kind:'door_gap'},cue,flag,unknown,{...cue,kind:'lift'},{...cue,kind:'preservation'}])),
    revision(measured([cue],[{frames:cue.frames,note:cue.note,state:cue.state,kind:cue.kind}])),
    compare({signals:[{...flag,frames:[42,44]},unknown]}),
    inspect({route:'director'},{brief:held,correction:decision}),inspect({route:'protect'},{correction:preserve})]
  for (const data of valid) {
    repairs.push(data)
    assert.deepEqual(await call('repair_plans',repairScope),data)
  }
  const [director,continuity]=guide.critics
  const invalid=[
    compare({signals:[{...contact,frames:[42,44]}]}),
    inspect(measured(['entry','recipient','contact','order','object','reach','gesture'].map(kind=>({...contact,kind})))),
    revision(measured([contact])),inspect(measured([{...contact,raw:'Private.'}])),revision(measured([cue,flag])),revision(measured([unknown])),
    inspect(measured([cue],[flag])),inspect(measured([cue],[{...cue,note:'Changed.'}])),
    inspect(measured([cue],[{...cue,frames:[6]}])),inspect(measured(undefined,[cue])),
    inspect(measured([cue,flag],[flag,cue])),compare({signals:[cue]}),
    ...[null,[],[cue,{...cue,frames:[6]}],[null],...[{state:'approved'},{kind:'other'},{note:''},
      {note:undefined},{raw:synthetic},{frames:[]},{frames:[4]},{frames:[9]},{frames:[7,6]},
      {frames:[6,6]},{frames:[5.5]},{frames:[5,6,7,8,9,10,11]}].map(change=>[{...cue,...change}])]
      .map(signals=>inspect(measured(signals))),
    {...report(),agents_unavailable:false},{...inspect(),agents_unavailable:true},
    inspect({},{correction:undefined}),inspect({},{correction:decision}),inspect({},{correction:preserve}),
    ...[{key:'invalid'},{correction_key:brief.key},{reason:' '},{route:'approve'},{route:'director'},{route:'protect'},
      {allowed:true},{requires_director:false},{requires_director:undefined},{payload:synthetic},revise,
      {revision:revise.revision},{variants:revise.variants},{rounds:[guide]},{rounds:[challenge,guide]},
      {rounds:[guide,challenge,alternate,alternate]},{rounds:[guide,challenge,{...alternate,kind:'challenge'}]},
      {rounds:[guide,{...challenge,samples:guide.samples,critics:guide.critics}]},
      {rounds:[guide,{...challenge,start:4}]},{rounds:[guide,{...challenge,clip:cut.id}]},
      ...[[0,5],[9,12],[5,31]].map(([start,end])=>({rounds:[
        round('guide',[start,start+2],edit.clip,start,end),round('challenge',[start+1,end-1],edit.clip,start,end)]})),
      ...[{clip:'unknown'},{samples:[5]},{samples:[7,5]},{samples:[5,5,7]},{samples:[4,5,7]},{samples:[5,7,9]},
        {editing:''},{sound:''},{light:' '},{red_cue:-1},{red_cue:9999},{qc:' '},{url:synthetic},{critics:[director]},{critics:[continuity,director]},
        {critics:[director,director]},{critics:[director,continuity,continuity]},
        ...[{model:continuity.model},{role:'qc'},{verdict:'approved'},{frame:6},{observation:' '},{fix:undefined},{fix:'Contradict the script.'},{raw:synthetic}]
          .map(change=>({critics:[{...director,...change},continuity]})),
      ].map(change=>({rounds:[{...guide,...change},challenge]})),
    ].map(change=>inspect(change)),
    ...[{revision:null},{revision:'Different.'},{variants:study.variants},{variants:revise.variants.toReversed()},
      textPreview(study.probe),textPreview(' '+study.probe),textPreview('x'.repeat(2001)),textPreview('file:local'),
      {rounds:[{...guide,critics:[{...director,verdict:'consistent'},continuity]},challenge]},
    ].map(change=>revision(change)),
    compare({},{coverage:undefined}),compare({},{coverage:[{...coverage[0],use:'exclude'}]}),
    compare({kind:'guide'}),compare({clip:edit.clip}),compare({start:41}),compare({end_exclusive:47}),
  ]
  for (const data of invalid) {
    repairs.push(data)
    assert.deepEqual(await call('repair_plans',repairScope,true),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.ok(calls.every(c=>c.method==='GET' && c.url===repairPath+'?project=demo&work=s1'))
})

test('repair feedback and rechecks have disjoint fields and require matching receipts',async t=>{
  const {call,calls,repairs}=await fixture(t,true)
  for (const body of [
    {...feedback,note:' '},{...feedback,note:'x'.repeat(601)},{...feedback,frame:-1},
    {...feedback,route:'submit'},{...feedback,kind:'approved'},{...feedback,request_id:'bad'},
    {...feedback,base_version:100},{...feedback,take_id:'alt'},{...feedback,allowed:true},{...feedback,brief_key:'x'},
    {...recheck,route:'regenerate'},{...recheck,take_frame:1.1},{...recheck,take_key:'x'},
    {...recheck,outcome:'accepted'},{...recheck,adjacent:false},{...recheck,preserved:false},
  ]) assert.equal((await call('record_repair',body,true)).error,'INVALID_INPUT')
  assert.equal(calls.length,0)
  for (const input of [feedback,recheck,{...feedback,request_id:randomUUID(),brief_key:'f'.repeat(64)},
    {...recheck,request_id:randomUUID(),brief_key:'a'.repeat(64),adjacent:false,outcome:'inconclusive'}]) {
    const receipt={allowed:false,request_id:input.request_id,version:input.base_version+1}
    repairs.push(receipt,{...receipt,allowed:true},{...receipt,version:input.base_version},
      {...receipt,request_id:randomUUID()},{...receipt,private:synthetic})
    assert.deepEqual(await call('record_repair',input),receipt)
    assert.deepEqual(calls.at(-1).body,input)
    while (repairs.length) assert.deepEqual(await call('record_repair',input,true),{allowed:false,error:'INVALID_RESPONSE'})
  }
  assert.ok(calls.every(c=>c.url===repairPath && c.method==='POST' && c.session))
})
