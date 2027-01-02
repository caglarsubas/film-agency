import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash, randomUUID } from 'node:crypto'
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { exportJWK, generateKeyPair, SignJWT } from 'jose'
import { context } from './chatgpt-fixture.mjs'

const original=globalThis.fetch
let unexpected=0
globalThis.fetch=async()=>{ unexpected++;throw Error('No external requests') }
after(()=>{ globalThis.fetch=original;assert.equal(unexpected,0) })
const {recordLimits,store}=await import('./chatgpt-catalog.mjs')
const {offlineResponse}=await import('./chatgpt-response.mjs')
const {simulate,subscription,syncCatalog,singleTurn,verifySubscription}=await import('./chatgpt-review.mjs')
const subject=randomUUID(), client='oaiapp_test', bearer=randomUUID()
const auth='https://auth.openai.com', api='https://api.openai.com/v1'
const {privateKey,publicKey}=await generateKeyPair('RS256')
const jwk={...await exportJWK(publicKey),kid:'fixture',alg:'RS256',use:'sig'}
const models=[{slug:'test',display_name:'Test'}]

function fixture(t,limits={},age=1000) {
  const home=mkdtempSync(join(tmpdir(),'pictal-worker-'))
  const dir=join(home,'FilmAgencyData','chatgpt-plan')
  const local=store(home)
  local.saveRegistration({client_id:client,subject_hash:createHash('sha256').update(subject).digest('hex')})
  const catalog_checked_at=new Date(Date.now()-age-60000).toISOString()
  local.saveReport({checked_at:catalog_checked_at,state:'checked',catalog:'listed',plan_permission:'verified',models})
  recordLimits(home,{app:'Pictal Studio',source:'chatgpt_settings_usage',catalog_checked_at,
    observed_at:new Date(Date.now()-age).toISOString(),weekly_limit_pct:10,used_pct:0,
    plan_enabled:true,automatic_reload:false,allow_app_credits:false,...limits})
  const state=()=>readdirSync(dir).sort().map(name=>[name,readFileSync(join(dir,name),'utf8')])
  const before=state()
  t.after(()=>{
    try { assert.deepEqual(state(),before) }
    finally { rmSync(home,{recursive:true,force:true}) }
  })
  const id=randomUUID(), lease=randomUUID()
  const job={request_id:id,revision:context.revision,context_id:context.context_id,
    model:'test',focus:'framing',base_version:0,catalog_checked_at,status:'prepared'}
  const actions=[]
  const io={home,readContext:async()=>context,command:async msg=>{
    actions.push(msg)
    if (msg.op==='sync') return {ok:true}
    assert.equal(msg.request_id,id)
    if (msg.op==='inspect') return {...job}
    if (msg.op==='claim') {
      assert.equal(job.status,'prepared')
      job.status='running'
      return msg.source==='simulation' ? {...job,lease,sample:'show_shoes'} : {...job,lease}
    }
    assert.equal(msg.op,'finish')
    assert.equal(msg.lease,lease)
    assert.equal(job.status,'running')
    job.status=msg.correction===null?'blocked':'pending'
    return {ok:true,status:job.status}
  }}
  return {id,job,io,actions}
}

test('one network attempt even on lost replies, without disclosing any input',async()=>{
  for (const lost of [false,true]) {
    const trace=[]
    let calls=0
    const send=singleTurn(async()=>{
      calls++
      if (lost) throw Error('response lost')
      return new Response(bearer)
    },event=>trace.push(event))
    const url=api+'/responses'
    const options={method:'POST',redirect:'error',headers:{Authorization:bearer},body:subject}
    await assert.rejects(send(url+'?extra',options))
    await assert.rejects(send(url,{...options,redirect:'follow'}))
    await assert.rejects(send(url,{...options,method:'GET'}))
    const first=send(url,options)
    if (lost) await assert.rejects(first)
    else await first
    await assert.rejects(send(url,options))
    assert.equal(calls,1)
    const expected=[{stage:'review',state:'started'}]
    if (!lost) expected.push({stage:'review',state:'returned',status:200})
    assert.deepEqual(trace,expected)
  }
})

test('sync projects only picker fields and simulation never uses a grant or external transport',async t=>{
  const {io,id,actions,job}=fixture(t)
  assert.deepEqual(await syncCatalog(io),{state:'synced',model_count:1,weekly_limit_pct:10,live:false})
  assert.deepEqual(actions.shift(),{op:'sync',models,weekly_limit_pct:10,catalog_checked_at:job.catalog_checked_at})
  assert.deepEqual(await simulate(id,io),{request_id:id,source:'simulation',status:'pending',
    correction:'show_shoes',requires_director:true})
  assert.deepEqual(actions.map(a=>a.op),['inspect','claim','finish'])
  assert.equal(actions[1].source,'simulation')
  await assert.rejects(simulate(id,io))
  assert.equal(actions.filter(a=>a.op==='claim').length,1)
})

test('no live CLI when called non-interactively, even with opt-in and a piped answer',()=>{
  const id=randomUUID(), worker=fileURLToPath(new URL('./chatgpt-review.mjs',import.meta.url))
  assert.throws(()=>execFileSync(process.execPath,[worker,'--subscription',id],{
    env:{PICTAL_CHATGPT_SINGLE_REVIEW:'1'},stdio:'pipe',input:'REVIEW '+id+'\n',
  }),e=>e.status===2 && JSON.parse(e.stderr).state==='live_disabled')
})

test('altered billing settings, old observations, exhausted quota and declined confirmation stop early',async t=>{
  const transport=()=>{unexpected++;throw Error()}
  for (const limits of [{weekly_limit_pct:100},{weekly_limit_pct:5},{plan_enabled:false},
    {automatic_reload:true},{allow_app_credits:true}]) {
    const {io,actions}=fixture(t,limits)
    await assert.rejects(syncCatalog(io),/check_app_limits/)
    assert.equal(actions.length,0)
  }
  for (const {io,id,actions} of [fixture(t,{used_pct:100}),fixture(t,{},900001)]) {
    await assert.rejects(subscription(id,io,{transport,confirm:()=>true}),/recheck_usage/)
    assert.equal(actions.length,0)
  }
  const {io,id,actions}=fixture(t)
  await assert.rejects(subscription(id,io,{transport,confirm:()=>false}),/not_confirmed/)
  assert.deepEqual(actions.map(a=>a.op),['inspect'])
})

async function exercise(t,scenario) {
  const {id,io,job,actions}=fixture(t)
  let nonce, turns=0
  const transport=async(url,init)=>{
    if (url===auth+'/api/accounts/oauth/token') {
      const now=Math.floor(Date.now()/1000)
      const id_token=await new SignJWT({sub:subject,iss:auth,aud:client,nonce,iat:now,exp:now+300})
        .setProtectedHeader({alg:'RS256',kid:jwk.kid}).sign(privateKey)
      return Response.json({access_token:bearer,id_token,token_type:'Bearer',expires_in:300,
        scope:'resource.invoke chatgpt.tokens.use.direct'})
    }
    if (url===auth+'/.well-known/jwks.json') return Response.json({keys:[jwk]})
    assert.equal(init.headers.Authorization,'Bearer '+bearer)
    if (url===api+'/models') {
      if (scenario==='changed') job.focus='motion'
      return Response.json({models:[{...models[0],visibility:scenario==='hidden'?'hide':'list'}]})
    }
    assert.equal(url,api+'/responses')
    const body=JSON.parse(init.body)
    assert.equal(body.model,job.model)
    assert.equal(body.store,false)
    assert.equal(body.stream,true)
    assert.equal(actions.at(-1).source,'subscription')
    turns++
    if (scenario==='quota') return new Response(null,{status:429})
    return offlineResponse('show_shoes')
  }
  const trace=[]
  const session=await subscription(id,io,{transport,notify:e=>trace.push(e),confirm:(prepared,brief)=>
    prepared.request_id===id && brief===context.brief})
  t.after(()=>session.stop())
  const loopback=url=>{
    assert.equal(new URL(url).hostname,'127.0.0.1')
    return original(url,{redirect:'manual'})
  }
  const start=await loopback(session.url)
  const q=new URL(start.headers.get('location')).searchParams
  assert.equal(q.get('client_id'),client)
  nonce=q.get('nonce')
  const callback=q.get('redirect_uri')+'?'+new URLSearchParams({state:q.get('state'),code:randomUUID()})
  const receipt=await loopback(callback)
  assert.equal(receipt.status,303)
  assert.equal((await loopback(callback)).status,404)
  const result=await session.finished
  assert.equal(JSON.stringify(actions).includes(bearer),false)
  assert.equal(JSON.stringify(trace).includes(bearer),false)
  if (turns) {
    assert.equal(trace.filter(e=>e.stage==='review' && e.state==='started').length,1)
    assert.equal(trace.at(-1).checkpoint,scenario==='quota' ? 'http_headers' : 'accepted')
  }
  return {result,turns,job,actions}
}

test('signed fixture and mocked catalog produce exactly one suggestion with no persistent grant',async t=>{
  const {result,turns,job,actions}=await exercise(t,'ok')
  assert.equal(result,'review_pending')
  assert.equal(turns,1)
  assert.equal(job.status,'pending')
  assert.equal(actions.at(-1).correction,'show_shoes')
})

test('quota rejection consumes the lease once, without fallback or retry',async t=>{
  const {result,turns,job,actions}=await exercise(t,'quota')
  assert.equal(result,'quota_exceeded')
  assert.equal(turns,1)
  assert.equal(job.status,'blocked')
  assert.equal(actions.at(-1).correction,null)
})

test('a changed request or withdrawn model during sign-in prevents the turn',async t=>{
  for (const scenario of ['changed','hidden']) {
    const {result,turns,job}=await exercise(t,scenario)
    assert.equal(result,'review_blocked')
    assert.equal(turns,0)
    assert.equal(job.status,'prepared')
  }
})

test('readback distinguishes a blocked subscription from an accepted suggestion and never claims',async t=>{
  const {id,io,job,actions}=fixture(t)
  job.status='blocked'
  const latest={request_id:id,model:job.model,focus:job.focus,status:'blocked',source:'subscription',correction:null}
  const current={context_id:job.context_id,revision:job.revision,proposal_version:job.base_version,
    models,weekly_limit_pct:10,catalog_checked_at:job.catalog_checked_at,mode:'offline',latest}
  const verify=(changes={})=>verifySubscription(id,{...io,readReview:async()=>({...current,...changes})})
  assert.deepEqual(await verify(),{revision:'v3',focus:'framing',source:'subscription',status:'blocked',
    correction:null,suggestion_verified:false,requires_director:true,retry:false,paid_fallback:false})
  for (const delta of [{source:'simulation'},{source:null},{focus:'motion'},{request_id:randomUUID()},
    {correction:'right_hand'},{model:'other'},{status:'pending'}]) {
    await assert.rejects(verify({latest:{...latest,...delta}}))
  }
  for (const delta of [{latest:null},{context_id:'b'.repeat(64)},{proposal_version:1},{revision:'v2'},
    {catalog_checked_at:'2025-01-01T00:00:00.000Z'},{weekly_limit_pct:100},{mode:'unavailable'}]) {
    await assert.rejects(verify(delta))
  }
  job.status='pending'
  latest.status='pending'
  await assert.rejects(verify())
  latest.correction='show_shoes'
  const accepted=await verify()
  assert.equal(accepted.suggestion_verified,true)
  assert.equal(accepted.correction,'show_shoes')
  assert.equal(accepted.requires_director,true)
  assert.ok(actions.every(a=>a.op==='inspect'))
})
