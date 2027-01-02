import assert from 'node:assert/strict'
import { chmodSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, test } from 'node:test'

const originalFetch=globalThis.fetch
let requests=0
globalThis.fetch=()=>{ requests++; throw Error('unexpected network request') }
after(()=>{
  globalThis.fetch=originalFetch
  assert.equal(requests,0)
})
const {recordLimits,status,store}=await import('./chatgpt-catalog.mjs')
const registration={client_id:'oaiapp_test',subject_hash:'b'.repeat(64)}

function fixture(t) {
  const home=mkdtempSync(join(tmpdir(),'pictal-limits-'))
  t.after(()=>rmSync(home,{recursive:true,force:true}))
  const dir=join(home,'FilmAgencyData','chatgpt-plan')
  const local=store(home)
  local.saveRegistration(registration)
  const now=Date.now()
  const catalog={checked_at:new Date(now-60000).toISOString(),state:'checked',catalog:'listed',
    plan_permission:'verified',models:[{slug:'test',display_name:'Test'}]}
  local.saveReport(catalog)
  const input={source:'chatgpt_settings_usage',app:'Pictal Studio',catalog_checked_at:catalog.checked_at,
    observed_at:new Date(now-1000).toISOString(),plan_enabled:true,weekly_limit_pct:100,used_pct:0,
    allow_app_credits:false,automatic_reload:false}
  return {home,dir,local,catalog,input,file:join(dir,'app-limits.json')}
}

function offline(r) {
  assert.equal(r.native_inference,false)
  assert.equal(r.paid_fallback,false)
  assert.equal(r.inference_calls,0)
  assert.equal(r.max_live_spend_usd,'0')
}

function unverified(home) {
  const r=status(home)
  assert.equal(r.credit_limit,'unverified')
  assert.equal(r.app_limits,undefined)
  offline(r)
}

test('a local app observation preserves the original catalog and exposes no registration data',t=>{
  const {home,dir,local,file,input,catalog}=fixture(t)
  const receipt=join(dir,'catalog-check.json')
  const before=readFileSync(receipt,'utf8')
  unverified(home)
  recordLimits(home,input)
  const r=status(home)
  assert.equal(r.historical,true)
  assert.equal(r.credit_limit,'observed_in_settings')
  assert.deepEqual(r.models,catalog.models)
  assert.deepEqual(r.app_limits,{...input,app_cap_blocks_credits:false,credit_use:'blocked_by_account'})
  offline(r)
  assert.equal(readFileSync(receipt,'utf8'),before)
  assert.equal(statSync(file).mode & 0o777,0o600)
  for (const value of [registration.client_id,registration.subject_hash,local.host,home]) {
    assert.ok(!JSON.stringify(r).includes(value))
    assert.ok(!readFileSync(file,'utf8').includes(value))
  }
})

test('app cap, account credit permission, automatic reload and plan use are independent',t=>{
  for (const [weekly_limit_pct,allow_app_credits,plan_enabled,credit_use] of [
    [100,false,true,'blocked_by_account'],[100,true,true,'possible'],
    [90,true,true,'blocked_by_app_limit'],[10,false,true,'blocked_by_app_limit'],
    [100,true,false,'plan_disabled'],
  ]) {
    for (const automatic_reload of [false,true]) {
      const {home,input}=fixture(t)
      const observed={...input,weekly_limit_pct,allow_app_credits,plan_enabled,automatic_reload,used_pct:100}
      recordLimits(home,observed)
      const r=status(home)
      offline(r)
      assert.equal(r.app_limits.credit_use,credit_use)
      assert.equal(r.app_limits.app_cap_blocks_credits,weekly_limit_pct<100)
      assert.equal(r.app_limits.used_pct,100)
    }
  }
})

test('invalid observations cannot overwrite an earlier valid record',t=>{
  const {home,input,file}=fixture(t)
  recordLimits(home,input)
  const before=readFileSync(file,'utf8')
  for (const bad of [
    {app:'Other'}, {source:'catalog'}, {plan_enabled:1}, {weekly_limit_pct:101},
    {weekly_limit_pct:-1}, {weekly_limit_pct:'10'}, {used_pct:101}, {used_pct:-1},
    {allow_app_credits:undefined}, {automatic_reload:'false'}, {credit_use:'possible'},
    {native_inference:true}, {observed_at:'bad'}, {observed_at:new Date(Date.now()+86400000).toISOString()},
    {observed_at:new Date(Date.parse(input.catalog_checked_at)-1000).toISOString()},
    {catalog_checked_at:new Date(Date.parse(input.catalog_checked_at)-1000).toISOString()},
  ]) {
    assert.throws(()=>recordLimits(home,{...input,...bad}))
    assert.equal(readFileSync(file,'utf8'),before)
  }
})

test('a new catalog or a declined grant invalidates the observation',t=>{
  const {home,local,input,catalog}=fixture(t)
  recordLimits(home,input)
  local.saveReport({...catalog,models:[{slug:'other',display_name:'Other'}]})
  unverified(home)
  local.saveReport({...catalog,checked_at:new Date().toISOString()})
  unverified(home)
  assert.throws(()=>recordLimits(home,input))
  local.saveReport({state:'consent_declined',checked_at:catalog.checked_at})
  unverified(home)
  assert.throws(()=>recordLimits(home,input))
})

test('identical retries preserve the snapshot and older observations cannot supersede it',t=>{
  const {home,input,file}=fixture(t)
  recordLimits(home,input)
  const before=statSync(file).ino
  recordLimits(home,{...input})
  assert.equal(statSync(file).ino,before)
  assert.throws(()=>recordLimits(home,{...input,allow_app_credits:true}))
  const newer={...input,observed_at:new Date().toISOString(),weekly_limit_pct:20}
  recordLimits(home,newer)
  assert.throws(()=>recordLimits(home,input))
  assert.equal(status(home).app_limits.weekly_limit_pct,20)
})

test('changing either verified identity or issued client invalidates saved limits',t=>{
  for (const fields of [{client_id:'oaiapp_other'},{subject_hash:'c'.repeat(64)}]) {
    const {home,dir,input}=fixture(t)
    recordLimits(home,input)
    writeFileSync(join(dir,'registration.json'),JSON.stringify({...registration,...fields}))
    unverified(home)
  }
})

test('insecure or malformed app snapshots cannot introduce credit or inference permissions',t=>{
  const {home,file,input}=fixture(t)
  recordLimits(home,input)
  chmodSync(file,0o644)
  unverified(home)
  chmodSync(file,0o600)
  const saved=JSON.parse(readFileSync(file,'utf8'))
  writeFileSync(file,JSON.stringify({...saved,observation:{...saved.observation,weekly_limit_pct:10}}))
  unverified(home)
  writeFileSync(file,JSON.stringify({...saved,native_inference:true,private:'hidden'}))
  unverified(home)
  assert.ok(!JSON.stringify(status(home)).includes('hidden'))
  writeFileSync(file,'{')
  unverified(home)
})

test('offline report requires matching evidence and safely renders only a dated summary',async t=>{
  const {exportReport}=await import('./chatgpt-catalog.mjs')
  const {home,local,input,catalog}=fixture(t)
  assert.throws(()=>exportReport(home))
  local.saveReport({...catalog,models:[{slug:'fixture',display_name:'<script>test</script>'}]})
  recordLimits(home,input)
  const file=exportReport(home)
  const page=readFileSync(file,'utf8')
  assert.equal(statSync(file).mode & 0o777,0o600)
  assert.match(page,/Private snapshot/)
  assert.match(page,/100%/)
  assert.match(page,/account switch blocks credit use/)
  assert.match(page,/&lt;script&gt;test/)
  assert.match(page,/Native inference is off/)
  for (const v of [registration.client_id,registration.subject_hash,local.host,home,'<script>','<img ']) {
    assert.ok(!page.includes(v))
  }
  local.saveReport({state:'consent_declined'})
  assert.throws(()=>exportReport(home))
})
