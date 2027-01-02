import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { test } from 'node:test'
import { desktopRequest } from './desktop.mjs'

const policy = {allowed:false, requires_director:true, native_inference:false,
  paid_fallback:false, submissions:0, max_live_spend_usd:'0'}
const change = {request_id:randomUUID(), revision:'v3', context_id:'b'.repeat(64), base_version:0, correction:'lock_wide'}
const {base_version,...rest} = change
const response = {...policy,...rest,version:base_version+1,status:'pending'}

test('Desktop refuses broad write flags and unrecognized combinations', () => {
  for (const args of [['--desktop','--allow-local-writes'],['--allow-proposals'],
    ['--desktop','--allow-proposals','--allow-local-writes']]) {
    const result = spawnSync(process.execPath,['mcp.mjs',...args],{input:'',timeout:5000})
    assert.equal(result.status,2)
    assert.equal(result.stdout.length,0)
  }
})
test('no archive, role or authority fields cross the response boundary', async () => {
  for (const extra of [{api_key:'fixture'},{approved:true},{allowed:true},{paid_fallback:true},
    {status:'approved'},{request_id:randomUUID()},{version:2},{revision:'v2'},{correction:'right_hand'}]) {
    await assert.rejects(desktopRequest(async()=>({...response,...extra}), 'propose_correction',change),
      {code:'INVALID_RESPONSE'})
  }
  assert.deepEqual(await desktopRequest(async()=>response,'propose_correction',change),response)
  for (const extra of [{work:'private'},{approve:true},{request_id:'missing'},{correction:'regenerate'}]) {
    await assert.rejects(desktopRequest(assert.fail,'propose_correction',{...change,...extra}),{code:'INVALID_INPUT'})
  }
  await assert.rejects(desktopRequest(assert.fail,'desktop_context',{id:'private'}),{code:'INVALID_INPUT'})
  await assert.rejects(desktopRequest(async()=>({allowed:false,project:'private'}),'desktop_context',{}),
    {code:'INVALID_RESPONSE'})
})
